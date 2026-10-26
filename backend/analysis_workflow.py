"""Explicitly armed, durable, once-per-job opening/full/correction phases.

Cloud requests never hold the ASR GPU lock. Restart never replays a reserved call.
Only complete durable ASR chunks are eligible; all new runtime execution is opt-in.
"""
import asyncio,copy,json,sqlite3,threading,time,uuid
from contextlib import contextmanager
from datetime import datetime,timezone
from fastapi import HTTPException,Request
from fastapi.responses import StreamingResponse
from .incremental_transcript import snapshot,opening_snapshot,digest
from .asr_checkpoint import read_json
from .long_analysis import AnalysisPlan,original_sources,checked_report,SYSTEM
from .analysis_budget import budgets
from .workflow_errors import failure_details
from .correction_proposals import validate_proposals,overlay
from . import citation_diagnostics as diagnostics
from .understanding_schema import normalize_detail_level

def opening_compatible(source,value):
    """Only the used canonical prefix is binding; appended text/metadata may grow."""
    if not isinstance(source,dict) or not isinstance(value,dict) or value.get('stable') is not True:return False
    current=value.get('transcript')
    if not isinstance(current,dict):return False
    try:
        original=original_sources(source);available=original_sources(current)
        if any(available.get(key)!=item for key,item in original.items()):return False
        for key in ('tokens','words','timestamps'):
            if isinstance(source.get(key),list):
                now=current.get(key)
                if not isinstance(now,list) or len(now)<len(source[key]):return False
                for before,after in zip(source[key],now):
                    if not isinstance(before,dict) or not isinstance(after,dict):return False
                    if any(before.get(field)!=after.get(field) for field in ('text','start','end')):return False
        return True
    except (ValueError,KeyError,TypeError,OverflowError):return False

class AnalysisWorkflow:
    def __init__(self,data,lookup,folder,analysis,watch=True):
        self.data,self.lookup,self.folder,self.analysis=data,lookup,folder,analysis
        self.lock=threading.RLock();self.runs={};self.watchers={};self.watch=watch;self.closing=False
        self.opening_events={}
        self.slots=getattr(analysis,'reader_slots',threading.BoundedSemaphore(2))
        self.snapshot_reader=lambda job:snapshot(job,self.folder(job))
    @contextmanager
    def db(self):
        con=sqlite3.connect(self.data()/'soundquill.sqlite3',timeout=10)
        try:
            with con:
                con.execute('CREATE TABLE IF NOT EXISTS analysis_workflows(job TEXT PRIMARY KEY,document TEXT NOT NULL)')
                con.execute('CREATE TABLE IF NOT EXISTS workflow_events(job TEXT NOT NULL,seq INTEGER NOT NULL,document TEXT NOT NULL,PRIMARY KEY(job,seq))')
                yield con
        finally:con.close()
    def job(self,identifier):return self.lookup(identifier)
    def load(self,identifier):
        with self.db() as con:row=con.execute('SELECT document FROM analysis_workflows WHERE job=?',(identifier,)).fetchone()
        return json.loads(row[0]) if row else None
    def save(self,doc,kind=None,**fields):
        with self.db() as con:
            con.execute('INSERT OR REPLACE INTO analysis_workflows VALUES (?,?)',(doc['job_id'],json.dumps(doc,ensure_ascii=False)))
            if kind:
                seq=con.execute('SELECT COALESCE(MAX(seq),0)+1 FROM workflow_events WHERE job=?',(doc['job_id'],)).fetchone()[0]
                event={'type':kind,'seq':seq,'job_id':doc['job_id'],'workflow_id':doc['workflow_id'],
                    'attempt_id':doc['attempt_id'],'timestamp':datetime.now(timezone.utc).isoformat(),**fields}
                if 'result' in event and len(json.dumps(event,ensure_ascii=False).encode())>65536:
                    event.pop('result');event.update(document_ref=True,result_available=True)
                con.execute('INSERT INTO workflow_events VALUES (?,?,?)',(doc['job_id'],seq,json.dumps(event,ensure_ascii=False)))
    def public(self,doc):
        if doc is None:return {'armed':False}
        result=copy.deepcopy(doc)
        self.check_opening(result,persist=False)
        self.retained_opening(result,result)
        extra=0
        for phase in ('full','opening','correction'):
            value=result['phases'][phase]
            if phase in ('full','opening'):
                value=diagnostics.public_document(value,context=phase,public_limit=max(4096,diagnostics.PUBLIC_BYTES-extra-4096))
                report=value['validation_report'];addition=diagnostics.size(report)+diagnostics.size(value.get('call_diagnostics',[]))
                if extra+addition>diagnostics.PUBLIC_BYTES:
                    value['validation_report']=diagnostics.compact_report(report,'public_diagnostic_limit')
                    value.pop('call_diagnostics',None);value['details_omitted_reason']='public_diagnostic_limit'
                    addition=diagnostics.size(value['validation_report'])
                extra+=addition
            value.pop('source_snapshot',None);result['phases'][phase]=value
        result.pop('request',None)
        return result
    def retained_opening(self,doc,result):
        """Derive an old opening from its saved event; never rewrite history."""
        opening=doc.get('phases',{}).get('opening',{})
        if doc.get('state') in ('superseded','cancelled','interrupted') or opening.get('source_expired') or opening.get('state')!='superseded' or opening.get('result') or not opening.get('reserved'):return
        job=self.job(doc['job_id']);source=opening.get('source_snapshot')
        if job.get('asr_attempt_id')!=doc.get('attempt_id') or not source or not opening.get('generation_id'):return
        if digest({'attempt':doc['attempt_id'],'scope':'opening','transcript':source})!=opening.get('input_revision'):return
        key=(doc['job_id'],doc['workflow_id'],doc['attempt_id'],opening['generation_id'])
        if key not in self.opening_events:
            with self.db() as con:
                rows=con.execute("SELECT document FROM workflow_events WHERE job=? AND json_extract(document,'$.type')='analysis_completed' AND json_extract(document,'$.phase')='opening' AND json_extract(document,'$.generation_id')=? ORDER BY seq DESC LIMIT 1",(doc['job_id'],opening['generation_id'])).fetchall()
            if len(self.opening_events)>=128:self.opening_events.pop(next(iter(self.opening_events)))
            self.opening_events[key]=json.loads(rows[0][0]) if rows else {}
        event=self.opening_events[key];saved=event.get('result')
        if any(event.get(k)!=doc.get(k) for k in ('job_id','workflow_id','attempt_id')) or event.get('validated') is not True or not isinstance(saved,dict) or saved.get('analysis_scope')!='opening' or saved.get('source_complete') is not False:return
        try:
            originals=original_sources(source)
            checked_report(saved,originals,16777216)
            snapshot=self.snapshot_reader(job)
            if not opening_compatible(source,snapshot):return
            current=original_sources(snapshot['transcript'])
            if any(current.get(key)!=original for key,original in originals.items()):return
            for point in saved['points']:
                for citation in point['citations']:
                    now=current.get(citation['segment_id'])
                    if not now or citation['quote'] not in now['text'] or (citation.get('start'),citation.get('end'))!=(now['start'],now['end']):return
        except (ValueError,KeyError,TypeError):return
        result['phases']['opening'].update(saved_result=saved,saved_result_verified=True,saved_result_origin='matching-validated-event')
    def read(self,identifier):
        self.job(identifier)
        with self.lock:return self.public(self.load(identifier))
    def check_opening(self,doc,value=None,persist=True):
        entry=doc.get('phases',{}).get('opening',{})
        if not entry.get('reserved') or entry.get('source_expired'):return not entry.get('source_expired')
        if doc.get('state') in ('superseded','cancelled','interrupted'):return False
        job=self.job(doc['job_id'])
        if value is None:value=self.snapshot_reader(job)
        compatible=(job.get('asr_attempt_id')==doc.get('attempt_id') and isinstance(value,dict)
                    and value.get('attempt_id')==doc.get('attempt_id') and opening_compatible(entry.get('source_snapshot'),value))
        if compatible:return True
        active=self.runs.get((doc['job_id'],'opening'))
        if active and persist:active['cancel'].set()
        entry.update(state='superseded',source_expired=True,stop_reason='opening_source_changed',result=None,draft=None,partial_result=None)
        entry.pop('saved_result',None);entry.pop('saved_result_verified',None)
        if persist:self.save(doc,'opening_source_changed',phase='opening',generation_id=entry.get('generation_id'),discard_provisional=True)
        return False
    def progress(self,identifier):
        job=self.job(identifier);value=self.snapshot_reader(job)
        result={k:v for k,v in value.items() if k!='transcript'};result['job_id']=identifier
        result['segments']=[{**s,'segment_id':f'seg{i+1:06d}'} for i,s in enumerate(result['segments'])]
        return result
    def authorized(self,fingerprint):
        configuration=self.analysis.configuration()
        return bool(configuration.get('configured') and configuration.get('text_upload_approved') and configuration.get('destination_fingerprint')==fingerprint)
    def arm(self,identifier,payload):
        with self.lock:
            if self.closing:raise HTTPException(503,'工作台正在退出。')
            job=self.job(identifier)
            if job.get('state')=='completed' and payload.get('opening_only') is not True:
                from .reader_policy import require_budget
                require_budget(job['transcript'],payload)
            if job.get('state') not in ('queued','running','completed'):raise HTTPException(409,'任务已停止，不能自动分析。')
            request=payload.get('request_id');fingerprint=payload.get('destination_fingerprint')
            if not isinstance(request,str) or not 0<len(request)<=100 or payload.get('allow_text_upload') is not True or not self.authorized(fingerprint):raise HTTPException(409,'请明确授权当前项目开篇、全文和可选纠错向已配置目的地发送文字。')
            template=payload.get('full_template_id','summary')
            try:detail_level=normalize_detail_level(payload.get('detail_level','medium'))
            except ValueError:raise HTTPException(400,'请选择短、中或长分析档位。') from None
            intent={'request_id':request,'destination_fingerprint':fingerprint,'attempt_id':payload.get('attempt_id'),
                    'full_template_id':template,'correction_enabled':payload.get('correction_enabled') is True,'detail_level':detail_level}
            if payload.get('opening_only') is True:intent['opening_only']=True
            if payload.get('budget_approved') is True:intent['budget_approved']=True
            previous=self.load(identifier)
            if previous:
                if previous['state']=='budget_required' and intent.get('budget_approved') and intent['attempt_id']==job.get('asr_attempt_id') and fingerprint==previous['destination_fingerprint']:
                    previous['request']['budget_approved']=True;previous['state']='armed';previous['phases']['full']['state']='pending'
                    self.save(previous,'budget_approved');self._watch(identifier);self.tick(identifier);return self.public(self.load(identifier))
                if {**previous['request'],'detail_level':previous['request'].get('detail_level','medium')}==intent:return self.public(previous)
                if intent['attempt_id']!=job.get('asr_attempt_id'):raise HTTPException(409,'转写attempt已变化，请刷新。')
                # An ASR resume may rebind the uncalled phases, but never calls opening again.
                if previous['state'] in ('superseded','interrupted') and payload.get('resume_uncalled_phases') is True and not previous['phases']['full']['reserved']:
                    previous['attempt_id']=intent['attempt_id'];previous['request']=intent;previous['state']='armed';previous['destination_fingerprint']=fingerprint
                    previous.update(source_revision=None,stable_char_count=0,pipeline_version=6)
                    previous['phases']['opening'].update(state='superseded' if previous['phases']['opening']['reserved'] else 'pending',result=None,draft=None,partial_result=None)
                    previous['phases']['full']['state']='pending'
                    previous['full_template_snapshot']=copy.deepcopy(self.analysis.template(template))
                    self.save(previous,'workflow_rebound');self._watch(identifier);self.tick(identifier);return self.public(self.load(identifier))
                raise HTTPException(409,'此任务已有自动分析记录；不重复调用。重新开始请使用新任务ID。')
            if payload.get('attempt_id')!=job.get('asr_attempt_id'):raise HTTPException(409,'转写attempt已变化，请刷新。')
            template_snapshot=copy.deepcopy(self.analysis.template(template))
            doc={'job_id':identifier,'workflow_id':uuid.uuid4().hex,'attempt_id':intent['attempt_id'],'request':intent,
                'full_template_snapshot':template_snapshot,'pipeline_version':6,
                'destination_fingerprint':fingerprint,'state':'armed','armed':True,'stable_char_count':0,'full_has_priority':True,
                'phases':{phase:{'state':'pending','reserved':False,'result':None,'draft':None} for phase in ('opening','full','correction')}}
            if intent.get('opening_only'):doc['authorization_generation']=self.analysis.configuration().get('authorization_generation')
            self.save(doc,'workflow_armed');self._watch(identifier);self.tick(identifier);return self.public(self.load(identifier))
    def ensure_opening(self,identifier):
        with self.lock:
            previous=self.load(identifier)
            if previous:return self.public(previous)
            config=self.analysis.configuration();job=self.job(identifier)
            if job.get('state') not in ('queued','running') or not config.get('auto_start',True) or not config.get('preanalysis',True) or not self.authorized(config.get('destination_fingerprint')):return {'armed':False}
            return self.arm(identifier,dict(request_id='auto-opening:'+identifier,attempt_id=job.get('asr_attempt_id'),destination_fingerprint=config['destination_fingerprint'],allow_text_upload=True,opening_only=True))
    def _watch(self,identifier):
        if not self.watch or identifier in self.watchers:return
        stop=threading.Event()
        def follow():
            try:
                while not stop.wait(.5):
                    self.tick(identifier)
                    with self.lock:
                        doc=self.load(identifier)
                        if not doc or doc['state']!='armed' or doc['phases']['full']['reserved']:break
            except Exception:
                with self.lock:
                    doc=self.load(identifier)
                    if doc and doc['state']=='armed':self._stop(doc,'interrupted','snapshot_unavailable')
            finally:
                with self.lock:self.watchers.pop(identifier,None)
        thread=threading.Thread(target=follow,daemon=True);self.watchers[identifier]=(stop,thread);thread.start()
    def _stop(self,doc,state,reason):
        doc['state']=state;doc['stop_reason']=reason
        for phase in ('opening','full','correction'):
            active=self.runs.get((doc['job_id'],phase))
            if active:active['cancel'].set()
            entry=doc['phases'][phase]
            if state=='superseded':entry['partial_result']=None
            if entry['state'] in ('pending','queued','running'):entry.update(state=state,result=None,draft=None)
        watcher=self.watchers.get(doc['job_id'])
        if watcher:watcher[0].set()
        self.save(doc,'workflow_stopped',reason=reason,discard_provisional=True)
    def cancel(self,identifier):
        self.job(identifier)
        with self.lock:
            doc=self.load(identifier)
            if not doc:raise HTTPException(404,'尚未开启自动分析。')
            if doc['state'] not in ('cancelled','superseded','interrupted'):self._stop(doc,'cancelled','user_cancelled')
            return self.public(doc)
    def tick(self,identifier):
        with self.lock:
            doc=self.load(identifier)
            if not doc or doc['state']!='armed' or self.closing:return
            job=self.job(identifier);attempt=job.get('asr_attempt_id')
            if doc['attempt_id'] is None and attempt:
                doc['attempt_id']=attempt;self.save(doc,'attempt_bound')
            if attempt!=doc['attempt_id']:self._stop(doc,'superseded','attempt_changed');return
            if not self.authorized(doc['destination_fingerprint']):self._stop(doc,'cancelled','destination_changed');return
            if doc.get('request',{}).get('opening_only'):
                config=self.analysis.configuration()
                if config.get('authorization_generation')!=doc.get('authorization_generation') or not config.get('preanalysis',True) or not config.get('auto_start',True):self._stop(doc,'cancelled','configuration_changed');return
            if job.get('state') in ('failed','cancelled','cancelling'):self._stop(doc,'cancelled','asr_stopped');return
            value=self.snapshot_reader(job)
            if value.get('cancelled'):self._stop(doc,'cancelled','asr_cancel_requested');return
            if value.get('attempt_id')!=doc['attempt_id'] or value.get('stable') is not True:return
            self.check_opening(doc,value)
            if value.get('revision') and value['revision']!=doc.get('source_revision'):
                doc.update(source_revision=value['revision'],stable_char_count=value['stable_char_count'])
                self.save(doc,'stable_transcript',revision=value['revision'],stable_char_count=value['stable_char_count'],mode=value['mode'],complete=value['complete'])
            if value.get('complete') and value.get('transcript'):
                if doc['request'].get('opening_only'):
                    # Complete-source analysis belongs exclusively to ReaderService.
                    active=self.runs.get((identifier,'opening'))
                    if active:active['cancel'].set()
                    for phase in ('full','correction'):doc['phases'][phase].update(state='skipped',skip_reason='reader_handles_full')
                    if doc['phases']['opening']['state'] in ('pending','queued','running'):doc['phases']['opening'].update(state='skipped',result=None,draft=None)
                    doc['state']='completed';self.save(doc,'workflow_completed');return
                from .reader_policy import transcript_budget
                policy=transcript_budget(value['transcript'])
                if policy['confirmationRequired'] and not doc['request'].get('budget_approved'):
                    doc['state']='budget_required';doc['budget']=policy;doc['phases']['full']['state']='budget_required'
                    self.save(doc,'budget_required');return
                opening=doc['phases']['opening'];active=self.runs.get((identifier,'opening'))
                if active:active['cancel'].set()
                if opening['state'] in ('pending','queued','running','completed'):
                    if opening['state']=='completed' and opening.get('result'):
                        opening.update(superseded_by_full=True,draft=None,partial_result=None)
                    else:opening.update(state='superseded' if opening['reserved'] else 'skipped',result=None,draft=None,partial_result=None)
                    self.save(doc,'full_priority',discard_provisional=True,phase='opening')
                self._reserve(doc,'full',value);return
            if value.get('finishing'):return  # Last chunk is durable; wait for verified final publication, not another opening call.
            if not doc['phases']['opening']['reserved']:
                opening=opening_snapshot(value)
                if opening:self._reserve(doc,'opening',opening)
    def _reserve(self,doc,phase,value):
        entry=doc['phases'][phase]
        if entry['reserved']:return
        generation=uuid.uuid4().hex;entry.update(reserved=True,state='queued',generation_id=generation,attempt_id=doc['attempt_id'],
            input_revision=value['revision'],source_snapshot=copy.deepcopy(value['transcript']),
            source_snapshot_digest=diagnostics.digest(value['transcript']),
            scope=phase,source_char_count=value.get('stable_char_count'),result=None,draft=None,partial_result=None)
        self.save(doc,'analysis_queued',phase=phase,generation_id=generation,input_revision=value['revision'],provisional_scope=phase=='opening')
        cancel=threading.Event();run={'cancel':cancel,'generation':generation,'attempt':doc['attempt_id']}
        thread=threading.Thread(target=self._execute,args=(doc['job_id'],phase,run),daemon=True);run['thread']=thread
        self.runs[(doc['job_id'],phase)]=run
        try:thread.start()
        except Exception:
            self.runs.pop((doc['job_id'],phase),None)
            error=RuntimeError();error.code='worker_start_failed'
            self.record_failure(doc,phase,error,'worker_start')
    def record_failure(self,doc,phase,error,stage):
        details=failure_details(error,stage);entry=doc['phases'][phase]
        draft=entry.get('draft')
        if details['error_code']=='credential_reflection':draft=None
        entry.update(state='cancelled' if details['error_code']=='cancelled' else 'failed',result=None,draft=draft,**details)
        self.save(doc,'analysis_failed',phase=phase,generation_id=entry.get('generation_id'),discard_provisional=details['error_code']=='credential_reflection',**details)
        if phase in ('full','correction'):
            doc['state']='completed_with_failure'
            if phase=='full' and not doc['phases']['correction']['reserved']:
                doc['phases']['correction'].update(state='skipped',skip_reason='full_failed')
            self.save(doc,'workflow_completed')
    def _current(self,identifier,phase,run):
        doc=self.load(identifier)
        if not doc or self.closing or run['cancel'].is_set() or doc['state']!='armed' or doc['attempt_id']!=run['attempt'] or doc['phases'][phase].get('generation_id')!=run['generation']:raise InterruptedError()
        job=self.job(identifier)
        if doc['request'].get('opening_only') and (self.analysis.configuration().get('authorization_generation')!=doc.get('authorization_generation') or not self.analysis.configuration().get('preanalysis',True)):
            self._stop(doc,'cancelled','configuration_changed');raise InterruptedError()
        cancellation=read_json(self.folder(job)/'asr_cancel.json')
        if isinstance(cancellation,dict) and cancellation.get('attempt_id')==run['attempt']:
            self._stop(doc,'cancelled','asr_cancel_requested');raise InterruptedError()
        if job.get('asr_attempt_id')!=run['attempt'] or job.get('state') in ('failed','cancelled','cancelling') or not self.authorized(doc['destination_fingerprint']):
            self._stop(doc,'superseded' if job.get('asr_attempt_id')!=run['attempt'] else 'cancelled','source_or_destination_changed');raise InterruptedError()
        if phase=='opening':
            if not self.check_opening(doc):raise InterruptedError()
            if job.get('state')=='completed':self.tick(identifier);raise InterruptedError()
        if phase in ('full','correction') and self.snapshot_reader(job).get('revision')!=doc['phases'][phase]['input_revision']:
            self._stop(doc,'superseded','source_revision_changed');raise InterruptedError()
        return doc
    def _execute(self,identifier,phase,run):
        provider=None;acquired=False;execution_step='preparation'
        try:
            while not self.slots.acquire(timeout=.1):
                if run['cancel'].is_set() or self.closing:raise InterruptedError()
            acquired=True
            with self.lock:
                doc=self._current(identifier,phase,run);entry=doc['phases'][phase];transcript=copy.deepcopy(entry['source_snapshot'])
                provider=self.analysis.build_provider();provider.check_ready()
                if getattr(provider,'fingerprint',None)!=doc['destination_fingerprint']:raise InterruptedError()
                entry['state']='running';self.save(doc,'analysis_started',phase=phase,generation_id=run['generation'],provisional_scope=phase=='opening')
                limits=budgets(self.analysis.configuration())
            owner=self
            class PhaseCancellation:
                def is_set(self):
                    if run['cancel'].is_set() or owner.closing:return True
                    with owner.lock:
                        try:owner._current(identifier,phase,run)
                        except InterruptedError:return True
                    return False
            cancellation=PhaseCancellation()
            def delta(text,*unused):
                with self.lock:
                    current=self._current(identifier,phase,run);entry=current['phases'][phase]
                    call_index=unused[0] if unused else 1
                    previous=entry.get('draft')
                    if not previous or previous.get('call_index')!=call_index:previous={'text':'','validated':False,'format':'json-draft','call_index':call_index}
                    else:previous=dict(previous)
                    previous['text']+=text
                    if len(previous['text'].encode())>limits['max_output_bytes']:raise ValueError('draft_limit')
                    entry['draft']=previous;self.save(current,'analysis_delta',phase=phase,generation_id=run['generation'],call_index=call_index,text=text,provisional=True,validated=False,format='json-draft')
            if phase=='correction':
                sources=list(original_sources(transcript).values())
                instruction=('仅提出转写修改建议，不执行改写。返回JSON {suggestions:[{segment_id,start_char,end_char,before,after,reason,confidence,kind,evidence:[{segment_id,quote}]}]}。'
                    '范围为来源片段内去前后空白前的Unicode字符半开范围，before须逐字匹配。kind为spelling/punctuation/proper_name/number/uncertain。'
                    '没有把握可空列表；人名数字无证据不可强改，证据仅来自提供的原始来源，不编引文。')
                messages=[{'role':'system','content':instruction},{'role':'user','content':json.dumps({'sources':sources},ensure_ascii=False)}]
                execution_step='provider_response'
                output=provider.generate_stream(messages,cancellation,delta)
                execution_step='report_validation'
                result=validate_proposals(output,transcript)
            else:
                template=copy.deepcopy(doc.get('full_template_snapshot') or self.analysis.template(doc['request']['full_template_id']))
                question='独立分析完整转写，开篇初判不是全文证据。先给简短概述，再分列有引用的要点与不确定性。'
                if phase=='opening':
                    template['body']='仅基于提供的开篇原始来源给视频初步定调；明确标注开篇初判、资料尚不完整，不外推全文。'
                    question='开篇初判：主题、表达方向和待全文验证的问题。'
                plan=AnalysisPlan(transcript,question,template,[],limits['input_budget_bytes'],limits['max_output_tokens'],limits['max_output_bytes'],limits,
                                  pipeline_version=doc.get('pipeline_version',5),detail_level=doc['request'].get('detail_level','medium'))
                def stage(name,completed,total,**fields):
                    with self.lock:
                        current=self._current(identifier,phase,run);pipeline_phase=fields.pop('phase',None)
                        self.save(current,'analysis_stage',phase=phase,pipeline_phase=pipeline_phase,generation_id=run['generation'],stage_name=name,completed_units=completed,total_units=total,**fields)
                def checkpoint(value):
                    with self.lock:
                        current=self._current(identifier,phase,run);entry=current['phases'][phase]
                        # AnalysisPlan calls this only after source validation, before the next cancellable stage.
                        entry['partial_result']={**copy.deepcopy(value),'draft':None,'analysis_scope':phase,
                            'source_revision':entry['input_revision'],'generation_id':run['generation'],'attempt_id':run['attempt']}
                        entry['draft']=None
                        self.save(current,'analysis_checkpoint',phase=phase,generation_id=run['generation'],
                            completed_source_chunks=value['completed_source_chunks'],total_source_chunks=value['total_source_chunks'])
                execution_step='analysis_processing'
                def diagnostic(value):
                    with self.lock:
                        current=self._current(identifier,phase,run);entry=current['phases'][phase]
                        diagnostics.retain_call(entry,value,plan.coverage['max_api_calls'])
                        self.save(current)
                result=plan.execute(provider,cancellation,stage,delta,checkpoint,diagnostic,
                    {'generation_id':run['generation'],'context':phase,'source_snapshot_digest':entry.get('source_snapshot_digest')})
                result.update(analysis_scope=phase,source_complete=phase=='full',provisional_scope=phase=='opening')
            with self.lock:
                current=self._current(identifier,phase,run);entry=current['phases'][phase]
                execution_step='result_persistence'
                entry.update(state='completed',result=result,draft=None,partial_result=None);self.save(current,'analysis_completed',phase=phase,generation_id=run['generation'],result=result,validated=True,provisional_scope=phase=='opening')
                if phase=='full':
                    if current['request']['correction_enabled']:self._reserve(current,'correction',{'revision':entry['input_revision'],'transcript':transcript,'stable_char_count':entry['source_char_count']})
                    else:current['phases']['correction']['state']='skipped';current['state']='completed';self.save(current,'workflow_completed')
                elif phase=='correction':current['state']='completed';self.save(current,'workflow_completed')
        except Exception as error:
            with self.lock:
                doc=self.load(identifier)
                if doc and doc['phases'][phase].get('generation_id')==run['generation'] and doc['phases'][phase]['state'] in ('queued','running'):
                    if run['cancel'].is_set():error=InterruptedError()
                    self.record_failure(doc,phase,error,execution_step)
        finally:
            try:
                if provider:
                    try:provider.close()
                    except Exception:
                        with self.lock:
                            doc=self.load(identifier)
                            if doc and doc['phases'][phase].get('generation_id')==run['generation']:
                                doc['phases'][phase]['cleanup_issue']='provider_close_failed';self.save(doc,'provider_cleanup_failed')
            finally:
                if acquired:self.slots.release()
                with self.lock:
                    if self.runs.get((identifier,phase)) is run:self.runs.pop((identifier,phase),None)
    def events(self,identifier,after):
        self.job(identifier)
        with self.db() as con:return [json.loads(r[0]) for r in con.execute('SELECT document FROM workflow_events WHERE job=? AND seq>? ORDER BY seq LIMIT 256',(identifier,after))]
    def diagnostic_point(self,identifier,phase,point_index,call_index=None):
        if phase not in ('opening','full'):raise HTTPException(404,'分析阶段不存在。')
        self.job(identifier)
        with self.lock:doc=self.load(identifier)
        if not doc:raise HTTPException(404,'自动分析记录不存在。')
        entry=doc['phases'][phase];raw=None
        selected=call_index
        if selected is None and entry.get('call_diagnostics'):selected=entry['call_diagnostics'][-1]['call_index']
        if selected is not None:
            with self.db() as con:
                rows=con.execute("SELECT json_extract(document,'$.text') FROM workflow_events WHERE job=? AND json_extract(document,'$.workflow_id')=? AND json_extract(document,'$.attempt_id')=? AND json_extract(document,'$.generation_id')=? AND json_extract(document,'$.phase')=? AND json_extract(document,'$.type')='analysis_delta' AND json_extract(document,'$.call_index')=? ORDER BY seq",(identifier,doc['workflow_id'],doc['attempt_id'],entry.get('generation_id'),phase,selected)).fetchall()
            raw=''.join(row[0] for row in rows if isinstance(row[0],str)) or None
        try:return diagnostics.report_for_document(entry,context=phase,point_index=point_index,call_index=call_index,raw_fallback=raw)
        except IndexError:raise HTTPException(404,'原回答没有该条要点。') from None
    def corrections(self,identifier):
        job=self.job(identifier)
        with self.lock:
            doc=self.load(identifier)
            result=(doc or {}).get('phases',{}).get('correction',{}).get('result')
            if not result:return {'original_immutable':True,'proposals':[],'view':[]}
            if job.get('asr_attempt_id')!=doc['attempt_id'] or digest(job.get('transcript'))!=digest(doc['phases']['full'].get('source_snapshot')):raise HTTPException(409,'原始转写身份已变化，不应用旧建议。')
            return {**copy.deepcopy(result),'view':overlay(job['transcript'],result['proposals'])}
    def decide(self,identifier,proposal_id,payload):
        decision=payload.get('decision')
        if decision not in ('accepted','rejected'):raise HTTPException(400,'请选择接受或拒绝建议。')
        with self.lock:
            result=self.corrections(identifier);doc=self.load(identifier)
            if not doc or not doc['phases']['correction'].get('result'):raise HTTPException(404,'尚无纠错建议。')
            if payload.get('source_digest')!=result.get('source_digest'):raise HTTPException(409,'来源摘要不匹配。')
            proposals=doc['phases']['correction']['result']['proposals']
            item=next((p for p in proposals if p['proposal_id']==proposal_id),None)
            if not item:raise HTTPException(404,'建议不存在。')
            if item['status']!=decision:
                item['status']=decision;item['needs_review']=False
                self.save(doc,'correction_decision',proposal_id=proposal_id,decision=decision)
            return self.corrections(identifier)
    def recover(self):
        with self.lock:
            self.closing=False
            with self.db() as con:docs=[json.loads(r[0]) for r in con.execute('SELECT document FROM analysis_workflows')]
            for doc in docs:
                if doc['state']=='armed':self._stop(doc,'interrupted','restart_requires_explicit_consent_no_call_replay')
    def shutdown(self):
        with self.lock:
            self.closing=True;threads=[r['thread'] for r in self.runs.values()]+[w[1] for w in self.watchers.values()]
            for r in self.runs.values():r['cancel'].set()
            for stop,_ in self.watchers.values():stop.set()
        deadline=time.monotonic()+5
        for thread in threads:
            if thread is not threading.current_thread():thread.join(max(0,deadline-time.monotonic()))

def install_workflow(app,data,lookup,folder,analysis):
    service=AnalysisWorkflow(data,lookup,folder,analysis)
    @app.get('/api/jobs/{identifier}/transcript-progress')
    def transcript_progress(identifier:str):return service.progress(identifier)
    @app.post('/api/jobs/{identifier}/analysis-workflow')
    def arm(identifier:str,payload:dict):return service.arm(identifier,payload)
    @app.post('/api/jobs/{identifier}/analysis-workflow/ensure-opening')
    def ensure_opening(identifier:str):return service.ensure_opening(identifier)
    @app.get('/api/jobs/{identifier}/analysis-workflow')
    def status(identifier:str):return service.read(identifier)
    @app.get('/api/jobs/{identifier}/analysis-workflow/phases/{phase}/diagnostics/points/{point_index}')
    def diagnostic_point(identifier:str,phase:str,point_index:int,call_index:int|None=None):
        return service.diagnostic_point(identifier,phase,point_index,call_index)
    @app.post('/api/jobs/{identifier}/analysis-workflow/cancel')
    def cancel(identifier:str):return service.cancel(identifier)
    @app.get('/api/jobs/{identifier}/analysis-workflow/events')
    async def events(identifier:str,request:Request,after_seq:int=0):
        if after_seq<0:raise HTTPException(400,'事件序号无效。')
        service.job(identifier)
        async def stream():
            cursor=after_seq;deadline=time.monotonic()+15
            while time.monotonic()<deadline and not await request.is_disconnected():
                batch=await asyncio.to_thread(service.events,identifier,cursor)
                for event in batch:cursor=event['seq'];yield json.dumps(event,ensure_ascii=False)+'\n'
                value=service.read(identifier)
                if not value.get('armed') or value.get('state')!='armed':break
                if len(batch)<256:await asyncio.sleep(.1)
        return StreamingResponse(stream(),media_type='application/x-ndjson')
    @app.get('/api/jobs/{identifier}/corrections')
    def corrections(identifier:str):return service.corrections(identifier)
    @app.post('/api/jobs/{identifier}/corrections/{proposal_id}/decision')
    def decide(identifier:str,proposal_id:str,payload:dict):return service.decide(identifier,proposal_id,payload)
    return service
