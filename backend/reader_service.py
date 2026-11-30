"""Persistent reader jobs on the existing configured provider and consent boundary."""
import copy, json, threading, time, uuid, sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from .asr_checkpoint import atomic_json, read_json
from .reader_contract import (
    LAYOUT_VERSION, LEGACY_PIPELINE_VERSION, OVERVIEW_TASK, PIPELINE_VERSION, PROMPT_VERSION, VERSION,
    ContractError, digest, layout_for, message, overview_depends_on_analysis, overview_packet, prompt,
    prompt_bytes, require, source_document, validate, validate_concise, validate_overview, validate_unit_analysis,
)
from .reader_diagnostics import failure_message, issue, safe_usage, failure_code, safe_timing
from .reader_policy import budget
from .request_gate import RequestGate,gated

ACTIVE={'queued','running','validating','repairing','slow'}
INVALID_REPLY = (ValueError, TypeError, KeyError)


def task_keys(stage, unit):
    if stage == 'unit_analysis':
        return (unit['id']+'/outline', unit['id']+'/bundle')
    if stage == 'concise':
        return (unit['id']+'/concise',)
    return (OVERVIEW_TASK,)


class ReaderService:
    def __init__(self,analysis):
        self.analysis=analysis;self.lock=threading.RLock();self.runs={};self.owners={};self.cooldowns={};self.source_cache={}
        if not hasattr(analysis,'request_gate'):analysis.request_gate=RequestGate(2)
        self.pool=ThreadPoolExecutor(max_workers=8,thread_name_prefix='reader')
    def source(self,project,layout=PIPELINE_VERSION):
        job=self.analysis.project(project)
        try:
            identity=getattr(self.analysis,'source_identity',lambda _:None)(project)
            with self.lock:
                key=(project,layout)
                cached=self.source_cache.get(key)
                if identity and cached and cached['revision']==identity:return cached
                source=source_document(job['transcript'],[project,job.get('asr_attempt_id')],layout)
                if identity:
                    if source['revision']!=identity:raise ValueError('source changed while reading')
                    if key not in self.source_cache and len(self.source_cache)>=8:self.source_cache.pop(next(iter(self.source_cache)))
                    self.source_cache[key]=source
                return source
        except (KeyError,ValueError,TypeError) as e:raise HTTPException(409,'完整来源暂不可用于分层分析；原始记录保留。') from e
    def path(self,project):return self.analysis.folder(self.analysis.lookup(project))/'reader-v1.json'
    def save(self,run):
        try:atomic_json(self.path(run['doc']['projectId']),run['doc'])
        except (OSError,sqlite3.Error):
            # A failed checkpoint must not keep sending paid follow-ups or report durable completion.
            run['cancel'].set();run['doc'].update(status='partial',stopReason='storage_unavailable',persistenceError='storage_unavailable')
            for state in run['doc']['tasks'].values():
                if state['status'] in ACTIVE:state.update(status='cancelled',message='保存失败，已暂停后续请求；此前已保存结果保留。')
            raise
    def audit(self,run,key,event,**fields):
        """Small batch-scoped lifecycle log. Never log prompts, source or model response text."""
        try:
            folder=run['folder']
            if not folder.is_dir():return
            directory=folder/'reader-diagnostics';directory.mkdir(exist_ok=True)
            path=directory/(run['doc']['batchId']+'.jsonl')
            row=dict(batchId=run['doc']['batchId'],sourceRevision=run['doc']['sourceRevision'],scope=key,event=event,unix=time.time(),offsetSeconds=round(time.monotonic()-run['began'],6),**fields)
            line=json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n'
            with self.lock:
                if len(line.encode('utf-8'))>32768 or path.exists() and path.stat().st_size>=1048576:return
                with path.open('a',encoding='utf-8') as target:target.write(line)
        except (OSError,ValueError):run['auditUnavailable']=True
    def finalize_diagnostics(self,run,key,attempts):
        if not attempts:return
        with self.lock:
            if self.runs.get(run['doc']['projectId']) is not run or run['doc'].get('persistenceError'):return
            state=run['doc']['tasks'][key]
            if state.get('batchId')!=run['doc']['batchId']:return
            state['attemptDiagnostics']=copy.deepcopy(attempts);run['doc']['seq']+=1
            try:self.save(run)
            except (OSError,sqlite3.Error,HTTPException):pass
    def get(self,project):
        with self.lock:
            source=self.source(project)
            policy=budget(source)
            run=self.runs.get(project)
            if run and run['doc']['status']=='running':self.eligible(run)
            doc=copy.deepcopy(run['doc'] if run else (read_json(self.path(project)) or {}))
            if doc and doc.get('sourceRevision')!=source['revision']:doc={}
            if doc and doc.get('pipelineVersion') in (None,LEGACY_PIPELINE_VERSION):
                source=self.source(project,layout_for(doc.get('pipelineVersion')))
                if doc.get('sourceRevision')!=source['revision']:doc={}
            if not run:
                for state in doc.get('tasks',{}).values():
                    if state['status'] in ACTIVE:state.update(status='interrupted',message='上次分析中断；可重试未完成项。')
            overview=doc.get('tasks',{}).get('document/overview')
            if overview and overview.get('status')=='ready':
                try:
                    self.check_overview(source,doc)
                except INVALID_REPLY as error:
                    # Read projection only: never rewrite the historical file or live run.
                    overview.pop('value',None)
                    overview.update(status='invalid',code='overview_history_invalid',issues=[issue(error)],readValidation='local-evidence-v1',message='已保存总括未通过当前引用范围校验；原始历史保留，其他已完成层仍可读。可显式重试总括。')
                    if doc.get('status')=='completed':doc['status']='partial'
            return dict(source=source,analysis=doc or None,budget=policy,dispatch=self.analysis.request_gate.snapshot())
    def ensure(self,project):
        """Automatic admission is persistent and at-most-once per source, including failure/cancel."""
        with self.lock:
            current=self.get(project);config=self.analysis.configuration()
            if current['analysis']:return dict(current,automatic='existing')
            if not config.get('auto_start',True):return dict(current,automatic='disabled')
            if not config.get('configured') or not config.get('text_upload_approved'):return dict(current,automatic='configure')
            if current['budget']['confirmationRequired']:return dict(current,automatic='budget_required')
            doc=self.start(project,dict(sourceRevision=current['source']['revision'],allow_text_upload=True,
                destination_fingerprint=config['destination_fingerprint'],concurrency=config.get('reader_concurrency',2),
                request_id='auto:'+current['source']['revision']))
            return dict(current,analysis=doc,automatic='started')
    def saved_bundle(self,source,unit,tasks):
        outline,bundle=(tasks.get(key,{}) for key in task_keys('unit_analysis',unit))
        require(outline.get('status')=='ready' and bundle.get('status')=='ready',
                'overview_dependency_unready','$.tasks')
        saved=outline['value']
        raw=dict(schema=VERSION,sourceRevision=source['revision'],sourceId=unit['id'],
                 **{k:saved[k] for k in ('title','claims','conditionIds')})
        skeleton=validate(raw,'outline',source,unit)
        require(skeleton==saved,'skeleton_mismatch','$.outline')
        return validate(bundle['value'],'bundle',source,unit,skeleton)

    def packet(self,source,tasks,basis=None):
        bundles={}
        if overview_depends_on_analysis(source):
            for index,unit in enumerate(source['units']):
                if basis is not None and (index>=len(basis) or basis[index].get('basis')!='analysis'):
                    continue
                try:bundles[unit['id']]=self.saved_bundle(source,unit,tasks)
                except INVALID_REPLY:
                    if basis is not None:raise
        return overview_packet(source,bundles,basis=basis)

    def check_overview(self,source,doc):
        version=doc.get('pipelineVersion')
        layout_for(version)
        row=doc['tasks'][OVERVIEW_TASK]
        if version==PIPELINE_VERSION:
            basis=row.get('evidenceBasis')
            require(isinstance(basis,list) and all(isinstance(item,dict) for item in basis),
                    'overview_basis_mismatch','$.evidenceBasis')
            reports=self.packet(source,doc['tasks'],basis)['reports']
        elif version==LEGACY_PIPELINE_VERSION:
            reports=[dict(sourceId=u['id'],sentences=u['sentences']) for u in source['units']]
        else:
            reports=self.overview_reports(source,doc['tasks'])
        return validate(row['value'],'overview',source,reports=reports)

    def overview_reports(self,source,tasks):
        """Rebuild the unversioned overview's original whitelist."""
        rows=[]
        for index,unit in enumerate(source['units']):
            path=f'$.units[{index}]'
            value=self.saved_bundle(source,unit,tasks)
            used={sid for claim in value['claims'] for sid in claim['sentenceIds']}
            require(bool(used),'missing_overview_evidence',path+'.bundle.claims')
            rows.append(dict(sourceId=unit['id'],title=value['title'],takeaway=value['takeaway'],sentences=[s for s in unit['sentences'] if s['id'] in used]))
        return rows
    def current(self,run):
        return self.runs.get(run['doc']['projectId']) is run and not run['cancel'].is_set()
    def stop(self,run,reason):
        """Stop publication without changing completed/failed history or discarding ready values."""
        run['cancel'].set()
        for token in run.get('observations',{}).values():self.observe_finish(token,'cancelled')
        doc=run['doc']
        active=[state for state in doc['tasks'].values() if state['status'] in ACTIVE]
        if not active and doc['status']!='running':return
        doc['status']='cancelled';doc['seq']+=1;doc['stopReason']=reason
        for state in active:
            state.update(status='cancelled',message='已停止发布；已完成结果保留。')
        try:self.save(run)
        except HTTPException as error:
            if error.status_code!=404:raise
        except (OSError,sqlite3.Error):pass  # Cancellation remains effective even if its marker cannot be saved.
    def eligible(self,run):
        """Revalidate live consent, source and run identity before requests, cache use and writes."""
        with self.lock:
            if not self.current(run):return False
            reason=self.scope_change(run['doc']['projectId'],run['doc']['sourceRevision'],
                                     run['fingerprint'],run['authorization_generation'])
            if reason:
                self.stop(run,reason);return False
            return True
    def scope_change(self,project,revision,fingerprint,generation):
        try:
            config=self.analysis.configuration()
            if not (config.get('configured') and config.get('text_upload_approved')
                    and config.get('destination_fingerprint')==fingerprint
                    and config.get('authorization_generation')==generation):
                return 'authorization_changed'
            identity=getattr(self.analysis,'source_identity',None)
            if identity:current_revision=identity(project)
            else:
                job=self.analysis.project(project)
                current_revision=digest([[project,job.get('asr_attempt_id')],job['transcript']])
            return None if current_revision==revision else 'source_changed'
        except Exception:return 'validation_unavailable'
    def emit(self,run,keys,status,values=None,attemptDiagnostics=None,usage=None,**fields):
        with self.lock:
            if not self.eligible(run):return False
            doc=run['doc'];tasks=doc['tasks'];doc['seq']+=1
            if isinstance(keys,str):keys=(keys,)
            previous={key:tasks[key] for key in keys}
            if status in {'ready','failed','invalid','timeout'}:fields.setdefault('message','')
            for key in keys:
                state=dict(previous[key],status=status,batchId=doc['batchId'],
                           sourceRevision=doc['sourceRevision'],scope=key.split('/')[0],**fields)
                if values is not None:state['value']=values[key]
                tasks[key]=state
            if attemptDiagnostics is not None:tasks[keys[0]]['attemptDiagnostics']=attemptDiagnostics
            if usage is not None:tasks[keys[0]]['usage']=usage
            states=[state['status'] for state in tasks.values()]
            doc['status']='running' if any(state in ACTIVE for state in states) else 'completed' if all(state=='ready' for state in states) else 'partial'
            try:self.save(run)
            except (OSError,sqlite3.Error):
                # Roll back unpublished values. The failed save already cancelled the run.
                for key,state in previous.items():
                    if state['status'] in ACTIVE:
                        state=dict(state,status='cancelled',message='保存失败，已暂停后续请求；此前已保存结果保留。')
                    tasks[key]=state
                return False
            return True

    def reusable_tasks(self,source,previous,cache_key):
        if previous.get('cacheKey')!=cache_key or previous.get('pipelineVersion')!=PIPELINE_VERSION:return {}
        saved=previous.get('tasks',{});tasks={}
        for unit in source['units']:
            try:self.saved_bundle(source,unit,saved)
            except INVALID_REPLY:pass
            else:
                for key in task_keys('unit_analysis',unit):tasks[key]=saved[key]
            key,=task_keys('concise',unit)
            if saved.get(key,{}).get('status')=='ready':
                try:validate(saved[key]['value'],'concise',source,unit,source_basis=True)
                except INVALID_REPLY:pass
                else:tasks[key]=saved[key]
        if saved.get(OVERVIEW_TASK,{}).get('status')=='ready':
            try:self.check_overview(source,dict(previous,tasks={**tasks,OVERVIEW_TASK:saved[OVERVIEW_TASK]}))
            except INVALID_REPLY:pass
            else:tasks[OVERVIEW_TASK]=saved[OVERVIEW_TASK]
        return {key:dict(copy.deepcopy(state),cached=True) for key,state in tasks.items()}

    def start(self,project,payload):
        source=self.source(project);config=self.analysis.configuration()
        concurrency=payload.get('concurrency',config.get('reader_concurrency',2))
        if type(concurrency) is not int or concurrency not in (1,2,4,8):raise HTTPException(422,'阅读分析并发请选择1、2、4或8。')
        if not config.get('configured') or not config.get('text_upload_approved') or payload.get('allow_text_upload') is not True or payload.get('destination_fingerprint')!=config.get('destination_fingerprint') or payload.get('sourceRevision')!=source['revision']:
            raise HTTPException(409,'请确认当前项目来源与已配置模型的文字发送范围；未发送。')
        with self.lock:
            policy=budget(source)
            if policy['confirmationRequired'] and payload.get('budget_approved') is not True:
                raise HTTPException(428,dict(code='budget_required',budget=policy))
            prior=self.runs.get(project)
            previous=read_json(self.path(project)) or {}
            saved=prior['doc'] if prior else previous
            request_id=payload.get('request_id')
            if request_id is not None and (not isinstance(request_id,str) or not 0<len(request_id)<=100):raise HTTPException(422,'请求标识无效。')
            if request_id and saved.get('sourceRevision')==source['revision'] and saved.get('requestId')==request_id:return copy.deepcopy(saved)
            remaining=self.cooldowns.get(config['destination_fingerprint'],0)-time.monotonic()
            if remaining>0:raise HTTPException(429,'服务限流，请在 '+str(int(remaining)+1)+' 秒后重试；未发送新请求。')
            old=self.runs.get(project)
            if old and self.current(old) and old['doc']['status']=='running':raise HTTPException(409,'当前已有分层阅读任务，请先取消或等待。')
            cache_key=digest([source['revision'],config['destination_fingerprint'],VERSION,PROMPT_VERSION,PIPELINE_VERSION,LAYOUT_VERSION,config.get('deep_thinking',False)])
            tasks=self.reusable_tasks(source,previous,cache_key)
            queue=[]
            for unit in source['units']:
                for stage in ('concise','unit_analysis'):
                    keys=task_keys(stage,unit)
                    if not all(key in tasks for key in keys):
                        tasks.update({key:{'status':'queued'} for key in keys})
                        queue.append((stage,unit))
            overview_pending=OVERVIEW_TASK not in tasks
            if overview_pending:tasks[OVERVIEW_TASK]={'status':'queued'}
            pending_analysis=sum(stage=='unit_analysis' for stage,_ in queue)
            if overview_pending and (not overview_depends_on_analysis(source) or not pending_analysis):
                queue.insert(min(2,len(queue)),('overview',None))
                overview_pending=False
            doc=dict(projectId=project,sourceRevision=source['revision'],requestId=request_id,batchId=uuid.uuid4().hex,cacheKey=cache_key,model=config.get('model'),destination=config.get('base_url'),schema=VERSION,promptVersion=PROMPT_VERSION,pipelineVersion=PIPELINE_VERSION,generationOptions={'deepThinking':config.get('deep_thinking',False)},concurrency=concurrency,status='running' if queue else 'completed',seq=0,tasks=tasks)
            for key,state in tasks.items():state.update(batchId=doc['batchId'],sourceRevision=source['revision'],scope=key.split('/')[0])
            if self.scope_change(project,source['revision'],config['destination_fingerprint'],config.get('authorization_generation')):
                raise HTTPException(409,'来源或文字发送授权发生变化；未启动新批次。')
            gate=self.analysis.request_gate
            run=dict(doc=doc,source=source,folder=self.path(project).parent,cancel=threading.Event(),factory=getattr(self.analysis,'build_provider',self.analysis.provider_factory),gate=gate,fingerprint=config['destination_fingerprint'],authorization_generation=config.get('authorization_generation'),timeout=config.get('request_timeout_seconds',120),began=time.monotonic(),observations={},queue=queue,active=0,concurrency=concurrency,rate_limited=False,pending_analysis=pending_analysis,overview_pending=overview_pending)
            self.save(run)
            if old:old['cancel'].set()
            self.runs[project]=run
            gate.configure(config.get('reader_concurrency',concurrency),config.get('adaptive_concurrency',True))
            self.dispatch(run)
            return copy.deepcopy(doc)
    def cancel(self,project):
        with self.lock:
            run=self.runs.get(project)
            if not run:return self.get(project)['analysis']
            self.stop(run,'user_cancelled');return copy.deepcopy(run['doc'])
    def observe_begin(self,run):
        begin=getattr(self.analysis,'begin_external_observation',None)
        return begin(run['fingerprint'],run['authorization_generation']) if begin else None
    def observe_finish(self,token,state):
        finish=getattr(self.analysis,'finish_external_observation',None)
        if finish:finish(token,state)
    def call(self,run,stage,unit=None):
        keys=task_keys(stage,unit)
        key=keys[0]  # One request, one audit and diagnostic trace (outline owns the pair).
        if not self.emit(run,keys,'running',waitBeforeStageSeconds=round(time.monotonic()-run['began'],3)):return
        provider=None;acquired=False;slots=getattr(self.analysis,'reader_slots',None);stop=threading.Event();expired=threading.Event();began=time.monotonic();finished=threading.Event()
        attempts=[];token=None;phase='waiting_worker'
        service=self
        class Cancellation:
            def is_set(self):return stop.is_set() or not service.eligible(run)
        def publish(status,**fields):
            with self.lock:
                if Cancellation().is_set():return False
                return self.emit(run,keys,status,**fields)
        def timeout():
            with self.lock:
                if finished.is_set():return
                expired.set();stop.set()
                snapshot=copy.deepcopy(attempts)
                if snapshot:
                    snapshot[-1]['outcome']='timeout'
                    snapshot[-1].setdefault('providerSeconds',round(time.monotonic()-request_began,3))
                    snapshot[-1]['providerTiming']=safe_timing(provider)
                timing=safe_timing(provider);timeout_phase=timing.get('phase',phase) if phase=='waiting_gate' else phase
                waiting=timeout_phase in ('waiting_worker','waiting_gate','preparing')
                self.audit(run,key,'timeout',phase=timeout_phase,cancelRequestedUnix=time.time(),providerTiming=timing)
                self.emit(run,keys,'timeout',code='queue_timeout' if waiting else 'validation_timeout' if timeout_phase=='validating' else 'request_timeout',timeoutPhase=timeout_phase,message='排队或准备超过本项时限；本次尝试未发出。' if waiting else '本项处理超时；可以继续阅读。连接真正结束前仍占并发槽。',elapsedSeconds=round(time.monotonic()-began,3),attemptDiagnostics=snapshot)
                self.observe_finish(token,'timeout')
        def waiting():
            with self.lock:
                if not finished.is_set() and not stop.is_set():self.emit(run,keys,'slow',message='仍在等待模型；全文和已完成内容可继续阅读。')
        timer=threading.Timer(run['timeout'],timeout);timer.daemon=True;timer.start()
        slow=threading.Timer(8,waiting);slow.daemon=True;slow.start()
        try:
            source=run['source']
            packet=None
            if stage=='overview':
                with self.lock:
                    packet=self.packet(source,run['doc']['tasks'])
            if slots:
                while not slots.acquire(timeout=.1):
                    if Cancellation().is_set():return None
                acquired=True
                if Cancellation().is_set():return None
            provider=gated(run['factory'](),run['gate'],lambda:self.eligible(run));provider.check_ready()
            provider.on_lifecycle=lambda event,timing:self.audit(run,key,event,attempt=len(attempts),providerTiming=safe_timing(provider),gate=run['gate'].snapshot())
            if getattr(provider,'fingerprint',None)!=run['fingerprint']:raise ValueError('模型目的地已变化，请重新确认。')
            errors=None
            for attempt in range(2):
                if Cancellation().is_set():return None
                phase='preparing'
                if attempt and not publish('repairing',message='正在根据校验结果修复本项回复，最多修复一次。'):return None
                messages=prompt(stage,source,unit,packet,errors)
                message_bytes=prompt_bytes(messages)
                with self.lock:
                    # Admission is the in-flight linearization point, ordered with 429.
                    # Message preparation (including repairs) precedes this gate; network
                    # execution follows outside the lock so providers remain concurrent.
                    if Cancellation().is_set():return None
                    if run['rate_limited']:
                        publish('deferred',code='rate_limited',message='服务限流；未发送本项后续请求，请稍后重试。');return None
                    request_began=time.monotonic()
                    token=self.observe_begin(run);run['observations'][key]=token
                    run['admissionSequence']=run.get('admissionSequence',0)+1
                    row=dict(batchId=run['doc']['batchId'],attempt=attempt+1,outcome='requesting',admissionSequence=run['admissionSequence'],requestStartOffsetSeconds=round(time.monotonic()-run['began'],3),requestMessageBytes=message_bytes);attempts.append(row)
                if Cancellation().is_set():return None
                phase='waiting_gate';self.audit(run,key,'attempt_queued',attempt=attempt+1)
                try:value=provider.generate(messages,Cancellation())
                except Exception as e:
                    # Only complete stopped JSON with a safe wrapper is eligible for normalization.
                    if getattr(e,'code',None)=='invalid_output_json' and getattr(e,'last_response_diagnostics',{}).get('model_finish_reason')=='stop':value=getattr(e,'partial',{}).get('text','')
                    else:
                        row.update(outcome='timeout' if expired.is_set() else 'failed',error={'code':'request_timeout' if expired.is_set() else failure_code(e),'path':'$'})
                        raise
                finally:
                    row.update(providerSeconds=round(time.monotonic()-request_began,3),usage=safe_usage(provider),providerTiming=safe_timing(provider))
                    self.audit(run,key,'request_finalized',attempt=attempt+1,outcome=row['outcome'],providerTiming=row['providerTiming'],usage=row['usage'])
                if Cancellation().is_set():return None
                if not publish('validating',attemptDiagnostics=copy.deepcopy(attempts)):return None
                phase='validating'
                validation_began=time.monotonic();normalizations=[]
                try:
                    if stage=='unit_analysis':
                        result=validate_unit_analysis(value,source,unit,normalizations)
                        values={keys[0]:result['outline'],keys[1]:result['bundle']}
                    elif stage=='concise':
                        values={key:validate_concise(value,source,unit,normalizations,relaxed_compression=attempt > 0)}
                    else:values={key:validate_overview(value,source,packet,normalizations)}
                except INVALID_REPLY as e:
                    errors=[issue(e)];row.update(outcome='invalid',error=errors[0],normalizations=normalizations,validationSeconds=round(time.monotonic()-validation_began,6))
                    self.observe_finish(token,'invalid')
                    if not publish('validating',attemptDiagnostics=copy.deepcopy(attempts)):return None
                    if not attempt:continue
                    publish('invalid',code=errors[0]['code'],message=message(errors[0]['code'],detail=errors[0].get('detail')),
                            issues=errors,elapsedSeconds=round(time.monotonic()-began,3));return None
                row.update(outcome='ready',normalizations=normalizations,validationSeconds=round(time.monotonic()-validation_began,6))
                with self.lock:
                    if Cancellation().is_set():return None
                    finished.set()
                    metadata=dict(elapsedSeconds=round(time.monotonic()-began,3))
                    if packet is not None:metadata['evidenceBasis']=packet['basis']
                    if not self.emit(run,keys,'ready',values=values,usage=safe_usage(provider),attemptDiagnostics=copy.deepcopy(attempts),**metadata):return None
                    self.observe_finish(token,'succeeded')
                return
        except ContractError as error:
            publish('invalid',code=error.code,message=message(error.code,detail=error.detail),issues=[issue(error)])
        except Exception as e:
            if not expired.is_set() and not run['cancel'].is_set():
                if failure_code(e)=='rate_limited':
                    with self.lock:
                        if not self.eligible(run):return None
                        run['rate_limited']=True
                        delay=getattr(e,'retry_after_s',None)
                        delay=delay if type(delay) in (int,float) and 0<=delay<=3600 else 30
                        self.cooldowns[run['fingerprint']]=max(self.cooldowns.get(run['fingerprint'],0),time.monotonic()+delay)
                publish('failed',code=failure_code(e),message=failure_message(e),elapsedSeconds=round(time.monotonic()-began,3),attemptDiagnostics=copy.deepcopy(attempts))
                self.observe_finish(token,'failed')
            return None
        finally:
            if stop.is_set() or run['cancel'].is_set():self.observe_finish(token,'timeout' if expired.is_set() else 'cancelled')
            finished.set();timer.cancel();slow.cancel()
            try:
                if provider:
                    try:provider.close()
                    except Exception:
                        with self.lock:
                            if self.eligible(run):self.emit(run,keys,run['doc']['tasks'][key]['status'],cleanupIssue='provider_close_failed')
            finally:
                if acquired:slots.release()
                if expired.is_set() and attempts:attempts[-1]['outcome']='timeout'
                self.finalize_diagnostics(run,key,attempts)
                self.audit(run,key,'stage_settled',stageSeconds=round(time.monotonic()-began,6),status=run['doc']['tasks'][key]['status'])
    def dispatch(self,run):
        """Called under lock. Never wait on a dependency inside a pool worker."""
        if not self.eligible(run):return
        if run['rate_limited']:
            run['queue'].clear()
            for key,state in list(run['doc']['tasks'].items()):
                if state['status']=='queued':self.emit(run,key,'deferred',code='rate_limited',message='服务限流，暂停本批次未发请求；已完成内容保留。请稍后显式重试，可选择并发 1。')
            return
        while run['queue'] and run['active']<run['concurrency']:
            stage,unit=run['queue'].pop(0)
            run['active']+=1
            project=run['doc']['projectId'];self.owners[project]=self.owners.get(project,0)+1
            self.pool.submit(self.branch,run,stage,unit)
    def branch(self,run,stage,unit):
        try:
            with self.lock:
                if not self.eligible(run) or run['rate_limited']:return
            self.call(run,stage,unit)
        finally:
            with self.lock:
                run['active']-=1;self.owners[run['doc']['projectId']]-=1
                if stage=='unit_analysis':
                    run['pending_analysis']-=1
                    if run['overview_pending'] and not run['pending_analysis']:
                        run['queue'].append(('overview',None))
                        run['overview_pending']=False
                self.dispatch(run)
                if not run['active'] and not run['queue']:
                    self.audit(run,'document','batch_settled',status=run['doc']['status'],taskCounts=dict(Counter(t['status'] for t in run['doc']['tasks'].values())))
    def shutdown(self):
        with self.lock:
            for project in list(self.runs):self.cancel(project)
        self.pool.shutdown(wait=False,cancel_futures=True)

def install_reader(app,analysis,media_available):
    service=ReaderService(analysis)
    @app.get('/api/jobs/{project}/reader')
    def read(project:str):return JSONResponse(dict(service.get(project),mediaAvailable=media_available(project)))
    @app.post('/api/jobs/{project}/reader/start')
    def start(project:str,payload:dict):return service.start(project,payload)
    @app.post('/api/jobs/{project}/reader/ensure')
    def ensure(project:str):return dict(service.ensure(project),mediaAvailable=media_available(project))
    @app.post('/api/jobs/{project}/reader/cancel')
    def cancel(project:str):return service.cancel(project)
    return service
