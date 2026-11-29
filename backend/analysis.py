"""Project-scoped local chat, template snapshots and durable NDJSON events.

No tools, lookup, downloads or GPU imports. The user-configured API requires an
approved text plan and uses the existing application's scheduling lock.
"""
import hashlib
import asyncio
import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager
from fastapi import HTTPException,Request
from fastapi.responses import StreamingResponse
from .summary import SummaryUnavailable
from .providers import OpenAICompatibleProvider,normalize_base_url
from .long_analysis import AnalysisPlan,DEFAULT_INPUT_BYTES
from .qa_analysis import QAPlan,QA_SCHEMA
from .asr_checkpoint import atomic_json,read_json
from .revalidation import recovery_key,revalidate_received,revalidate_received_chunk
from .analysis_budget import DEFAULTS,budgets
from .workflow_errors import failure_details
from .analysis_preferences import merge_resource_overrides,describe_resource_limits,migrate_input_budget,INPUT_BUDGET_MIGRATION_VERSION
from .request_gate import RequestGate,gated
from .understanding_schema import normalize_detail_level
from . import citation_diagnostics as diagnostics

BUILTINS=(('analyst','分析','提炼观点、论据与联系，区分资料事实和推断。'),
          ('summary','摘要','先以一整段连贯总述串起中心思想、作者意图、主要论证和结论，意图不明直说。同次给有来源的主题/子主题及知识联系，不造关系。再列分论点和引文；仅列原文明示的行动项，不适用省略。'),
          ('review','审核','审核内容中的事实陈述、证据与结论是否一致；标出来源不足、矛盾、遗漏及需要人工核实的风险，不虚构证据或作合规认证。'),
          ('challenge','质疑','审视论据缺口、隐含前提及不确定性，不虚构反证。'),
          ('qa','问答','仅依据资料简洁回答问题，附少量原文引文。'))
ACTIVE=('queued','running','cancelling')
MAX_INLINE_TERMINAL_BYTES=65536
RANGES_REVALIDATION_BYTES=16*1024*1024+65536
def encode(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def text(value,name,maximum):
    if not isinstance(value,str) or not value.strip() or len(value)>maximum:raise HTTPException(400,f'{name}为空或超过{maximum}字符。')
    return value.strip()

class AnalysisService:
    def __init__(self,data,lookup,folder,gpu_lock):
        self.data,self.lookup,self.folder,self.gpu_lock=data,lookup,folder,gpu_lock
        self.lock=threading.RLock();self.runs={};self.provider_factory=self.default_provider
        self.reader_slots=threading.BoundedSemaphore(8)
        self.request_gate=RequestGate(4)
        self.api_config={}
        self.preferences={};self.preferences_root=None;self.approved_destination=None
        self.authorization_generation=0
        self.external_observation=None;self.external_sequence=0
    def load_preferences(self):
        root=str(self.data().resolve())
        if self.preferences_root==root:return
        with self.db() as con:row=con.execute('SELECT document FROM analysis_settings WHERE id=1').fetchone()
        saved=json.loads(row[0]) if row else {}
        self.preferences=migrate_input_budget(saved)
        if self.preferences!=saved:
            with self.db() as con:con.execute('INSERT OR REPLACE INTO analysis_settings VALUES (1,?)',(encode(self.preferences),))
        self.api_config={};self.approved_destination=None;self.preferences_root=root
        self.authorization_generation+=1
        self.external_observation=None
    def default_provider(self):
        self.load_preferences()
        if not self.api_config.get('api_key'):raise SummaryUnavailable('请先配置用户选择的云API地址、模型和本次会话密钥。')
        provider=OpenAICompatibleProvider(**self.api_config)
        provider.deep_thinking=self.preferences.get('deep_thinking',False)
        return provider
    def build_provider(self):
        config=self.configuration();generation=config['authorization_generation'];fingerprint=config.get('destination_fingerprint')
        provider=self.provider_factory();requires_consent=getattr(provider,'requires_text_consent',False)
        def authorized():
            current=self.configuration()
            return (not requires_consent or current.get('text_upload_approved')) and current.get('authorization_generation')==generation and current.get('destination_fingerprint')==fingerprint
        return gated(provider,self.request_gate,authorized)
    def configuration(self):
        with self.lock:
            self.load_preferences()
            described=describe_resource_limits(self.preferences)
            described['effective_limits']=budgets({**self.preferences,**self.api_config})
            value={**self.preferences,**{k:v for k,v in self.api_config.items() if k!='api_key'},**described['effective_limits'],**described}
            value.update(provider='openai-compatible',configured=bool(self.api_config.get('api_key')),auth_source='session-memory',persistent=False,preferences_persistent=True)
            from .reader_policy import preferences
            value.update(preferences(self.preferences))
            self.request_gate.configure(value['reader_concurrency'],value['adaptive_concurrency'])
            value['reader_dispatch']=self.request_gate.snapshot()
            if value.get('base_url') and value.get('model'):value['destination_fingerprint']=hashlib.sha256((value['base_url'].rstrip('/')+'\n'+value['model']).encode()).hexdigest()
            value['text_upload_approved']=bool(value.get('configured') and self.approved_destination==value.get('destination_fingerprint'))
            value['authorization_generation']=self.authorization_generation
            value['external_observation']=self.external_observation.copy() if self.external_observation else None
            if value.get('base_url'):value['completion_url']=value['base_url'].rstrip('/')+'/chat/completions'
            return value
    def configure(self,payload:dict):
        with self.lock:
            self.load_preferences()
            normalized,was_completion_url=normalize_base_url(payload.get('base_url'),payload.get('model'))
            same_destination=normalized==self.api_config.get('base_url') and payload.get('model','').strip()==self.api_config.get('model')
            key=payload.get('api_key') or (self.api_config.get('api_key') if same_destination else None)
            from .reader_policy import preferences
            behavior=preferences(self.preferences,payload)
            overrides=merge_resource_overrides(self.preferences,payload);limits=budgets(overrides)
        provider=OpenAICompatibleProvider(normalized,payload.get('model'),key,**limits)
        try:provider.check_ready()
        except (ValueError,RuntimeError) as error:raise HTTPException(400,str(error))
        finally:provider.close()
        with self.lock:
            self.api_config=dict(base_url=provider.base_url,model=provider.model,api_key=key,**limits)
            self.preferences=dict(base_url=provider.base_url,model=provider.model,input_budget_migration_version=INPUT_BUDGET_MIGRATION_VERSION,**overrides,**behavior)
            with self.db() as con:con.execute('INSERT OR REPLACE INTO analysis_settings VALUES (1,?)',(encode(self.preferences),))
            if payload.get('allow_text_upload',True) is True:self.approved_destination=provider.fingerprint
            elif payload.get('allow_text_upload') is False or not same_destination:self.approved_destination=None
            # A later approval cannot revive requests admitted before revocation/configuration changes.
            self.authorization_generation+=1
            self.external_observation=None
        value=self.configuration();value['url_normalized']=was_completion_url;return value
    def begin_external_observation(self,fingerprint,generation):
        """Session-only status for a real reader request, bound to current saved config."""
        with self.lock:
            config=self.configuration()
            if not config['text_upload_approved'] or fingerprint!=config.get('destination_fingerprint') or generation!=self.authorization_generation:return None
            self.external_sequence+=1
            token=(generation,fingerprint,self.external_sequence)
            self.external_observation=dict(state='pending',authorization_generation=generation,destination_fingerprint=fingerprint,request_sequence=self.external_sequence)
            return token
    def finish_external_observation(self,token,state):
        with self.lock:
            config=self.configuration();current=self.external_observation
            if not token or not current or not config['text_upload_approved']:return
            if token!=(self.authorization_generation,config.get('destination_fingerprint'),current['request_sequence']):return
            if current['state']!='pending' or state not in {'succeeded','invalid','failed','timeout','cancelled'}:return
            current.update(state=state,completed_at=datetime.now(timezone.utc).isoformat())
    @contextmanager
    def db(self):
        con=sqlite3.connect(self.data()/'soundquill.sqlite3',timeout=10)
        try:
            with con:
                con.execute('CREATE TABLE IF NOT EXISTS prompt_templates(id TEXT PRIMARY KEY,document TEXT NOT NULL)')
                con.execute('CREATE TABLE IF NOT EXISTS chat_sessions(id TEXT PRIMARY KEY,project TEXT NOT NULL,created TEXT NOT NULL)')
                con.execute('CREATE TABLE IF NOT EXISTS chat_turns(id TEXT PRIMARY KEY,project TEXT NOT NULL,session TEXT NOT NULL,request_id TEXT NOT NULL,payload TEXT NOT NULL,document TEXT NOT NULL,UNIQUE(project,session,request_id))')
                con.execute('CREATE TABLE IF NOT EXISTS generation_events(generation TEXT NOT NULL,project TEXT NOT NULL,seq INTEGER NOT NULL,document TEXT NOT NULL,PRIMARY KEY(generation,seq))')
                con.execute('CREATE TABLE IF NOT EXISTS analysis_settings(id INTEGER PRIMARY KEY,document TEXT NOT NULL)')
                yield con
        finally:con.close()
    def templates(self):
        builtins=[dict(id=k,name=n,body=b,kind=k,version=3 if k=='summary' else 2 if k=='review' else 1,editable=False) for k,n,b in BUILTINS]
        with self.db() as con:custom=[json.loads(row[0]) for row in con.execute('SELECT document FROM prompt_templates ORDER BY rowid')]
        return builtins+custom
    def template(self,identifier):
        found=next((x for x in self.templates() if x['id']==identifier),None)
        if not found:raise HTTPException(404,'模板不存在。')
        return found
    def create_template(self,payload:dict):
        value=dict(id=uuid.uuid4().hex,name=text(payload.get('name'),'模板名称',80),body=text(payload.get('body'),'模板正文',8000),kind='custom',version=1,editable=True)
        with self.lock,self.db() as con:con.execute('INSERT INTO prompt_templates VALUES (?,?)',(value['id'],encode(value)))
        return value
    def edit_template(self,identifier,payload,delete=False):
        with self.lock:
            value=self.template(identifier)
            if not value['editable']:raise HTTPException(403,'内置角色不能修改或删除。')
            if payload.get('expected_version')!=value['version']:raise HTTPException(409,'模板已更新，请刷新后再编辑。')
            if not delete:value.update(name=text(payload.get('name',value['name']),'模板名称',80),body=text(payload.get('body',value['body']),'模板正文',8000),version=value['version']+1)
            with self.db() as con:
                if delete:con.execute('DELETE FROM prompt_templates WHERE id=?',(identifier,))
                else:con.execute('UPDATE prompt_templates SET document=? WHERE id=?',(encode(value),identifier))
            return {'deleted':True} if delete else value
    def project(self,identifier):
        job=self.lookup(identifier)
        if job['state']!='completed' or not job.get('transcript',{}).get('segments'):raise HTTPException(409,'聊天需要成功且带可靠时间段的转写。')
        return job
    def sessions(self,project):
        self.project(project)
        with self.db() as con:return [dict(id=row[0],project_id=project,created=row[1]) for row in con.execute('SELECT id,created FROM chat_sessions WHERE project=? ORDER BY rowid',(project,))]
    def session(self,project,session):
        self.project(project)
        with self.db() as con:row=con.execute('SELECT id FROM chat_sessions WHERE id=? AND project=?',(session,project)).fetchone()
        if not row:raise HTTPException(404,'当前项目中没有此会话。')
    def create_session(self,project):
        self.project(project);identifier=uuid.uuid4().hex;created=datetime.now(timezone.utc).isoformat()
        with self.db() as con:con.execute('INSERT INTO chat_sessions VALUES (?,?,?)',(identifier,project,created))
        return dict(id=identifier,project_id=project,created=created)
    def turns(self,project,session):
        self.session(project,session)
        with self.db() as con:values=[json.loads(row[0]) for row in con.execute('SELECT document FROM chat_turns WHERE project=? AND session=? ORDER BY rowid',(project,session))]
        result=[];remaining=diagnostics.PUBLIC_BYTES
        for index,value in enumerate(values):
            # Leave room for later compact identities/counts before spending
            # the shared allowance on the earlier reports' detailed points.
            allowance=max(0,remaining-4096*(len(values)-index-1))
            public=diagnostics.limit_public_diagnostics(self.with_revalidation(project,value),allowance)
            remaining-=diagnostics.public_diagnostic_size(public)
            result.append(public)
        return result
    def generation(self,project,identifier):
        return self.with_revalidation(project,self.raw_generation(project,identifier))
    def raw_generation(self,project,identifier):
        self.project(project)
        with self.db() as con:row=con.execute('SELECT document FROM chat_turns WHERE id=? AND project=?',(identifier,project)).fetchone()
        if not row:raise HTTPException(404,'当前项目中没有此生成。')
        return json.loads(row[0])
    def public_document(self,project,document):
        if document.get('pipeline_version')==7:return document.copy()
        return diagnostics.public_document(document,self.lookup(project).get('transcript'),'manual')
    def revalidation_path(self,project,document):
        key=recovery_key(document)
        return self.folder(self.project(project))/'revalidated-results'/(key+'.json') if key else None
    def with_revalidation(self,project,document):
        if document.get('pipeline_version')==7:return self.public_document(project,document)
        if (document.get('coverage') or {}).get('mode')=='full-chunked' and document.get('state')=='failed':
            try:
                with self.db() as con:history=[json.loads(row[0]) for row in con.execute('SELECT document FROM chat_turns WHERE project=? AND session=? AND rowid<(SELECT rowid FROM chat_turns WHERE id=?) ORDER BY rowid',(project,document['session_id'],document['generation_id']))]
                document['local_partial_revalidation']=revalidate_received_chunk(document,self.lookup(project)['transcript'],history)
            except (ValueError,TypeError,KeyError,AttributeError):pass
        path=self.revalidation_path(project,document)
        saved=read_json(path) if path and path.is_file() and path.stat().st_size<=RANGES_REVALIDATION_BYTES else None
        if isinstance(saved,dict):
            job=self.lookup(project);current=(job or {}).get('transcript')
            try:expected=revalidate_received(document,current)
            except (ValueError,TypeError):return self.public_document(project,document)
            if all(saved.get(key)==value for key,value in expected.items()):
                document['local_revalidation']=saved
            else:
                # Older sidecars lack completion diagnostics; recheck every old
                # value, then add the new limitation only to this read-only view.
                legacy={key:value for key,value in expected.items() if key!='validation_report'}
                legacy['result']={key:value for key,value in expected['result'].items() if key not in ('source_complete','completion_status')}
                if all(saved.get(key)==value for key,value in legacy.items()):
                    document['local_revalidation']={**saved,'result':expected['result'],'validation_report':expected['validation_report']}
        return self.public_document(project,document)
    def diagnostic_point(self,project,identifier,point_index,call_index=None):
        document=self.raw_generation(project,identifier)
        if document.get('pipeline_version')==7:raise HTTPException(404,'问答没有报告要点。')
        raw=None
        selected=call_index
        if selected is None and document.get('call_diagnostics'):selected=document['call_diagnostics'][-1]['call_index']
        # Events are existing local evidence, never another request. Bind one call only.
        if selected is not None and any(item.get('call_index')==selected for item in document.get('call_diagnostics',[])):
            with self.db() as con:
                rows=con.execute("SELECT json_extract(document,'$.text') FROM generation_events WHERE project=? AND generation=? AND json_extract(document,'$.type')='delta' AND json_extract(document,'$.call_index')=? ORDER BY seq",(project,identifier,selected)).fetchall()
            raw=''.join(row[0] for row in rows if isinstance(row[0],str)) or None
        try:return diagnostics.report_for_document(document,self.lookup(project).get('transcript'),'manual',point_index,call_index,raw)
        except IndexError:raise HTTPException(404,'原回答没有该条要点。') from None
    def revalidate(self,project,identifier):
        with self.lock:
            raw_document=self.raw_generation(project,identifier)
            if raw_document.get('pipeline_version')==7:raise HTTPException(409,'问答引文已在发布前核对。')
            document=self.with_revalidation(project,raw_document);job=self.project(project)
            try:result=revalidate_received(raw_document,job['transcript'])
            except ValueError as error:raise HTTPException(409,str(error)) from None
            result['revalidated_at']=datetime.now(timezone.utc).isoformat()
            path=self.revalidation_path(project,document)
            saved=document.get('local_revalidation')
            if saved and saved.get('revalidation_id')==result['revalidation_id']:return saved
            if path.exists():raise HTTPException(409,'已有本机校验文件不符合当前来源，原文件保留，未覆盖。')
            atomic_json(path,result)  # New sidecar only; failed turn/draft/events stay unchanged.
            return result
    def persist(self,run):
        with self.db() as con:con.execute('UPDATE chat_turns SET document=? WHERE id=?',(encode(run['document']),run['document']['generation_id']))
    def emit(self,run,kind,**fields):
        # Always called under the ownership lock; events survive client disconnect.
        doc=run['document'];run['seq']+=1
        event={k:doc[k] for k in ('project_id','session_id','turn_id','generation_id')}
        event.update(seq=run['seq'],type=kind,timestamp=datetime.now(timezone.utc).isoformat(),elapsed_s=round(time.monotonic()-run['began'],3),**fields)
        with self.db() as con:con.execute('INSERT INTO generation_events VALUES (?,?,?,?)',(doc['generation_id'],doc['project_id'],run['seq'],encode(event)))
    def events(self,project,identifier,after):
        self.raw_generation(project,identifier)
        with self.db() as con:return [json.loads(row[0]) for row in con.execute('SELECT document FROM generation_events WHERE generation=? AND project=? AND seq>? ORDER BY seq LIMIT 256',(identifier,project,after))]
    def terminal(self,run,kind,**fields):
        run['seq']+=1;doc=run['document'];event={k:doc[k] for k in ('project_id','session_id','turn_id','generation_id')}
        event.update(seq=run['seq'],type=kind,timestamp=datetime.now(timezone.utc).isoformat(),elapsed_s=round(time.monotonic()-run['began'],3),**fields)
        event=self.compact_terminal(event,doc)
        with self.db() as con:
            con.execute('UPDATE chat_turns SET document=? WHERE id=?',(encode(doc),doc['generation_id']))
            con.execute('INSERT INTO generation_events VALUES (?,?,?,?)',(doc['generation_id'],doc['project_id'],run['seq'],encode(event)))
    def compact_terminal(self,event,document):
        event['document_state']=document['state']
        if len(encode(event).encode('utf-8'))>MAX_INLINE_TERMINAL_BYTES:
            event.pop('result',None);event.pop('partial_result',None)
            event.update(document_ref=True,result_available=bool(document.get('result')),
                         partial_result_available=bool(document.get('partial_result')))
        return event
    def messages(self,job,question,template,history,detail_level='medium'):
        plan=self.plan(job,question,template,history,detail_level)
        return plan.message('map',sources=plan.chunks[0],output_bytes=plan.report_budget),plan.sources,plan.coverage
    def plan(self,job,question,template,history,detail_level='medium'):
        self.load_preferences()
        limits=budgets({**self.preferences,**self.api_config})
        qa=template['id']=='qa'
        plan_class=QAPlan if qa else AnalysisPlan
        try:return plan_class(job['transcript'],question,template,history,limits['input_budget_bytes'],limits['max_output_tokens'],limits['max_output_bytes'],limits,pipeline_version=7 if qa else 6,detail_level=detail_level)
        except ValueError as error:raise HTTPException(400,str(error))
    def start(self,project,session,payload):
        self.session(project,session)
        question=text(payload.get('question'),'问题',4000);request_id=text(payload.get('request_id'),'请求标识',100)
        try:detail_level=normalize_detail_level(payload.get('detail_level','medium'))
        except ValueError as error:raise HTTPException(400,str(error)) from None
        original=dict(question=question,template_id=payload.get('template_id','summary'),template_version=payload.get('template_version'),allow_text_upload=payload.get('allow_text_upload'),consent_mode=payload.get('consent_mode'),destination_fingerprint=payload.get('destination_fingerprint'),transcript_digest=payload.get('transcript_digest'),analysis_plan_digest=payload.get('analysis_plan_digest'),detail_level=detail_level)
        with self.lock:
            with self.db() as con:existing=con.execute('SELECT payload,document FROM chat_turns WHERE project=? AND session=? AND request_id=?',(project,session,request_id)).fetchone()
            if existing:
                previous=json.loads(existing[0]);previous.setdefault('detail_level','medium')
                if previous!=original:raise HTTPException(409,'相同请求标识的内容不一致。')
                return self.public_document(project,json.loads(existing[1]))
            history=self.turns(project,session)
            if any(turn['state'] in ACTIVE for turn in history):raise HTTPException(409,'此会话已有分析任务。')
            template=self.template(original['template_id'])
            if original['template_version'] is not None and original['template_version']!=template['version']:raise HTTPException(409,'模板版本已变化，请刷新。')
            job=self.project(project)
            from .reader_policy import require_budget
            require_budget(job['transcript'],payload)
            plan=self.plan(job,question,template,history,detail_level);coverage=plan.coverage
            try:provider=self.build_provider()
            except (RuntimeError,ValueError) as error:raise HTTPException(409,str(error))
            try:provider.check_ready()
            except (SummaryUnavailable,RuntimeError,ValueError) as error:
                provider.close();raise HTTPException(409,str(error))
            digest=hashlib.sha256(encode(job['transcript']).encode()).hexdigest()
            if payload.get('consent_mode')=='configured' and self.approved_destination!=getattr(provider,'fingerprint',None):
                provider.close();raise HTTPException(409,'请在分析服务设置中同意向当前目的地发送文字；未发送内容。')
            if getattr(provider,'requires_text_consent',False) and (payload.get('allow_text_upload') is not True or payload.get('destination_fingerprint')!=provider.fingerprint or payload.get('transcript_digest')!=digest or payload.get('analysis_plan_digest')!=plan.digest):
                provider.close();raise HTTPException(409,'请先确认本项目文字范围及当前API目的地；未发送内容。')
            identifier=uuid.uuid4().hex
            document=dict(project_id=project,session_id=session,turn_id=identifier,generation_id=identifier,request_id=request_id,question=question,template_snapshot=template.copy(),transcript_digest=digest,analysis_plan_digest=plan.digest,detail_level=detail_level,pipeline_version=plan.pipeline_version,model=provider.model,model_digest=getattr(provider,'model_digest',None),destination=getattr(provider,'base_url',None),state='queued',stage='waiting_gpu',coverage=coverage,result=None,error=None)
            if plan.result_schema!=QA_SCHEMA:diagnostics.save_snapshot(document,job['transcript'])
            run=dict(document=document,provider=provider,plan=plan,cancel=threading.Event(),seq=0,began=time.monotonic(),attempt=job.get('asr_attempt_id'))
            run['thread']=threading.Thread(target=self.work,args=(run,),daemon=True)
            try:
                with self.db() as con:con.execute('INSERT INTO chat_turns VALUES (?,?,?,?,?,?)',(identifier,project,session,request_id,encode(original),encode(document)))
                self.runs[identifier]=run;self.emit(run,'queued',stage_name='waiting_gpu',completed_units=0,total_units=None)
                run['thread'].start()
            except Exception:
                self.runs.pop(identifier,None)
                run['document'].update(state='failed',stage='failed',error='工作器未能启动。',result=None)
                self.terminal(run,'failed',error=run['document']['error'])
                provider.close();raise HTTPException(503,'工作器未能启动，请使用新请求重试。')
            return self.public_document(project,document)
    def work(self,run):
        acquired=False
        owner=self
        qa=run['plan'].result_schema==QA_SCHEMA
        class Cancellation:
            def is_set(self):
                if run['cancel'].is_set():return True
                try:
                    job=owner.lookup(run['document']['project_id'])
                    current=job.get('state')=='completed' and job.get('asr_attempt_id')==run['attempt'] and hashlib.sha256(encode(job.get('transcript')).encode()).hexdigest()==run['document']['transcript_digest'] and run['provider'].authorized()
                except (HTTPException,KeyError,ValueError):current=False
                if not current:run['cancel'].set()
                return not current
        cancellation=Cancellation()
        try:
            while not self.gpu_lock.acquire(timeout=.1):
                if cancellation.is_set():raise InterruptedError()
            acquired=True
            with self.lock:
                if cancellation.is_set():raise InterruptedError()
                run['document'].update(state='running',stage='generating');self.persist(run)
                self.emit(run,'stage',stage_name='generating',completed_units=0,total_units=None)
            def delta(value,call_index):
                with self.lock:
                    if cancellation.is_set():raise InterruptedError()
                    self.emit(run,'delta',text=value,provisional=True,validated=False,format='json-draft',call_index=call_index)
            def stage(name,completed,total,**fields):
                with self.lock:
                    if cancellation.is_set():raise InterruptedError()
                    run['document'].update(stage=name,progress=dict(completed_units=completed,total_units=total,**fields));self.persist(run)
                    self.emit(run,'stage',stage_name=name,completed_units=completed,total_units=total,**fields)
            def checkpoint(value):
                with self.lock:
                    if cancellation.is_set():raise InterruptedError()
                    run['document']['partial_result']=value
                    self.persist(run)
            def diagnostic(value):
                with self.lock:
                    if cancellation.is_set():raise InterruptedError()
                    diagnostics.retain_call(run['document'],value,run['plan'].coverage['max_api_calls'])
                    self.persist(run)
            result=run['plan'].execute(run['provider'],cancellation,stage,delta,checkpoint,diagnostic,
                {'generation_id':run['document']['generation_id'],'context':'manual',
                 'source_snapshot_digest':run['document'].get('analysis_source_snapshot_digest')})
            with self.lock:
                if cancellation.is_set():raise InterruptedError()
                self.emit(run,'stage',stage_name='validating',completed_units=0,total_units=1)
                self.emit(run,'stage',stage_name='saving',completed_units=1,total_units=1)
                run['document'].update(state='completed',stage='completed',result=result,partial_result=None)
                if qa:run['document']['qa_diagnostics']={'dropped_citations':run['plan'].dropped_citations}
                # Result and terminal event commit together: cancellation cannot race publication.
                self.terminal(run,'completed',result=result)
        except Exception as error:
            with self.lock:
                cancelled=run['cancel'].is_set() or isinstance(error,InterruptedError)
                run['document'].update(state='cancelled' if cancelled else 'failed',stage='cancelled' if cancelled else 'failed',result=None,error='分析已取消。' if cancelled else str(error),error_code=getattr(error,'code','cancelled' if cancelled else 'analysis_failed'),retryable=getattr(error,'retryable',False),retry_after_s=getattr(error,'retry_after_s',None),http_status=getattr(error,'http_status',None))
                partial=None if qa else getattr(error,'partial_result',None) or run['document'].get('partial_result')
                run['document'].update(failure_details(error,'analysis_processing'))
                if qa:run['document']['qa_diagnostics']={'dropped_citations':run['plan'].dropped_citations}
                if partial:run['document']['partial_result']=partial
                self.terminal(run,run['document']['state'],error=run['document']['error'],error_code=run['document']['error_code'],retryable=run['document']['retryable'],retry_after_s=run['document']['retry_after_s'],http_status=run['document']['http_status'],partial_result=partial,discard_provisional=getattr(error,'code',None)=='credential_reflection')
        finally:
            try:run['provider'].close()
            finally:
                if acquired:self.gpu_lock.release()
                with self.lock:self.runs.pop(run['document']['generation_id'],None)
    def cancel(self,project,identifier):
        with self.lock:
            value=self.generation(project,identifier);run=self.runs.get(identifier)
            if not run or value['state'] not in ACTIVE:raise HTTPException(409,'分析已结束或不在当前会话运行。')
            run['cancel'].set();run['document'].update(state='cancelling');self.persist(run)
            return self.public_document(project,run['document'])
    def recover(self):
        with self.lock,self.db() as con:
            rows=con.execute('SELECT id,project,document FROM chat_turns').fetchall()
            for identifier,project,raw in rows:
                value=json.loads(raw)
                if value['state'] not in ACTIVE:continue
                value.update(state='interrupted',stage='interrupted',result=None,error='服务中断，请用新请求重新分析。')
                seq=con.execute('SELECT COALESCE(MAX(seq),0)+1 FROM generation_events WHERE generation=?',(identifier,)).fetchone()[0]
                event={k:value[k] for k in ('project_id','session_id','turn_id','generation_id')};event.update(seq=seq,type='failed',error=value['error'],partial_result=value.get('partial_result'),timestamp=datetime.now(timezone.utc).isoformat())
                event=self.compact_terminal(event,value)
                con.execute('UPDATE chat_turns SET document=? WHERE id=?',(encode(value),identifier));con.execute('INSERT INTO generation_events VALUES (?,?,?,?)',(identifier,project,seq,encode(event)))
    def shutdown(self):
        with self.lock:
            runs=list(self.runs.values())
            for run in runs:run['cancel'].set()
        for run in runs:run['thread'].join(15)
        with self.lock:self.api_config={};self.preferences_root=None;self.approved_destination=None

def install_analysis(app,data,lookup,folder,gpu_lock):
    service=AnalysisService(data,lookup,folder,gpu_lock)
    app.get('/api/settings/analysis')(service.configuration)
    @app.post('/api/jobs/{project}/chat/generations/{identifier}/revalidate')
    def revalidate(project:str,identifier:str):return service.revalidate(project,identifier)
    @app.post('/api/settings/analysis')
    def configure(payload:dict):
        try:return service.configure(payload)
        except (RuntimeError,ValueError) as error:raise HTTPException(400,str(error))
    @app.post('/api/jobs/{project}/chat/sessions/{session}/preview')
    def preview(project:str,session:str,payload:dict):
        service.session(project,session);job=service.project(project)
        with service.lock:
            template=service.template(payload.get('template_id','summary'))
            if payload.get('template_version') is not None and payload['template_version']!=template['version']:raise HTTPException(409,'模板版本已变化，请刷新后预览。')
            plan=service.plan(job,text(payload.get('question'),'问题',4000),template,service.turns(project,session),payload.get('detail_level','medium'))
            from .reader_policy import transcript_budget
            sends=['all project transcript text in bounded chunks','question']
            if plan.result_schema==QA_SCHEMA:sends+=['bounded completed Q&A history','bounded intermediate Q&A and verified quotes']
            else:sends+=['template','bounded completed chat history','verified intermediate reports and original quotes']
            return dict(coverage=plan.coverage,budget=transcript_budget(job['transcript']),analysis_plan_digest=plan.digest,transcript_digest=hashlib.sha256(encode(job['transcript']).encode()).hexdigest(),destination=service.configuration(),sends=sends,media_uploaded=False)
    app.get('/api/templates')(service.templates)
    app.post('/api/templates')(service.create_template)
    @app.patch('/api/templates/{identifier}')
    def edit(identifier:str,payload:dict):return service.edit_template(identifier,payload)
    @app.delete('/api/templates/{identifier}')
    def delete(identifier:str,expected_version:int):return service.edit_template(identifier,{'expected_version':expected_version},True)
    app.get('/api/jobs/{project}/chat/sessions')(service.sessions)
    app.post('/api/jobs/{project}/chat/sessions')(service.create_session)
    @app.get('/api/jobs/{project}/chat/sessions/{session}/turns')
    def turns(project:str,session:str):return service.turns(project,session)
    @app.post('/api/jobs/{project}/chat/sessions/{session}/turns')
    def start(project:str,session:str,payload:dict):return service.start(project,session,payload)
    @app.get('/api/jobs/{project}/chat/generations/{identifier}')
    def generation(project:str,identifier:str):return service.generation(project,identifier)
    @app.get('/api/jobs/{project}/chat/generations/{identifier}/diagnostics/points/{point_index}')
    def diagnostic_point(project:str,identifier:str,point_index:int,call_index:int|None=None):
        return service.diagnostic_point(project,identifier,point_index,call_index)
    @app.post('/api/jobs/{project}/chat/generations/{identifier}/cancel')
    def cancel(project:str,identifier:str):return service.cancel(project,identifier)
    @app.get('/api/jobs/{project}/chat/generations/{identifier}/events')
    async def events(project:str,identifier:str,request:Request,after_seq:int=0):
        if after_seq<0:raise HTTPException(400,'事件序号无效。')
        service.generation(project,identifier)
        async def stream():
            cursor=after_seq;deadline=time.monotonic()+15
            while time.monotonic()<deadline and not await request.is_disconnected():
                batch=await asyncio.to_thread(service.events,project,identifier,cursor)
                for event in batch:
                    cursor=event['seq'];yield encode(event)+'\n'
                state=await asyncio.to_thread(service.raw_generation,project,identifier)
                if state['state'] not in ACTIVE and len(batch)<256:break
                if len(batch)<256:await asyncio.sleep(.1)
        return StreamingResponse(stream(),media_type='application/x-ndjson')
    return service
