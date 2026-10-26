import {readEvents} from './analysis-stream.js';

export const phaseNames={opening:'开篇初判',full:'全文分析',correction:'纠错建议'};
export const phaseStates={pending:'等待来源',queued:'已排队',running:'正在生成',completed:'已保存',failed:'失败',cancelled:'已停止',superseded:'已由新来源取代',skipped:'已跳过',interrupted:'连接已中断'};
export function validProgress(job,value){
 return !!value&&value.job_id===job.id&&value.attempt_id===(job.asr_attempt_id??null)&&value.stable===true&&typeof value.revision==='string'&&Array.isArray(value.segments);
}
export function sourceSegments(job,progress){
 if(job?.state==='completed')return (job.transcript?.segments||[]).map((s,i)=>({...s,segment_id:`seg${String(i+1).padStart(6,'0')}`}));
 return job&&validProgress(job,progress)?progress.segments:[];
}
export function currentWorkflow(job,doc){return !!doc?.armed&&doc.job_id===job.id&&doc.attempt_id===(job.asr_attempt_id??null);}
export function phaseResult(job,doc,phase){
 if(!currentWorkflow(job,doc)||['superseded','cancelled','interrupted'].includes(doc.state))return null;
 const item=doc.phases?.[phase],archived=phase==='opening'&&item?.state==='superseded'&&item.saved_result_verified===true&&item.saved_result_origin==='matching-validated-event';
 if(item?.source_expired)return null;
 const result=archived?item.saved_result:item?.state==='completed'?item.result:null;
 return Array.isArray(result?.points)&&result.analysis_scope===phase&&result.source_complete===(phase==='full')?result:null;
}
export function suppressOpeningDraft(entry){
 const saved=entry?.state==='completed'&&entry.result||entry?.saved_result_verified===true&&entry.saved_result_origin==='matching-validated-event';
 return saved?{...entry,draft:null,partial_result:null,superseded_by_full:true}:{...entry,result:null,draft:null,partial_result:null,state:entry?.state==='skipped'?'skipped':'superseded'};
}
export function phasePartial(job,doc,phase){
 if(!currentWorkflow(job,doc)||doc.state==='superseded'||phase==='opening'&&doc.phases?.full?.reserved)return null;
 const entry=doc.phases?.[phase],value=entry?.partial_result;
 if(!['queued','running','failed','cancelled','interrupted'].includes(entry?.state)||value?.complete!==false||
  value.analysis_scope!==phase||value.source_revision!==entry.input_revision||value.generation_id!==entry.generation_id||value.attempt_id!==doc.attempt_id)return null;
 return Array.isArray(value.verified_reports)&&Number.isSafeInteger(value.completed_source_chunks)&&value.completed_source_chunks>0&&
  value.completed_source_chunks===value.verified_reports.length&&Number.isSafeInteger(value.total_source_chunks)&&value.total_source_chunks>=value.completed_source_chunks?value:null;
}
export function phaseDraft(job,doc,phase){
 if(!currentWorkflow(job,doc)||['superseded','cancelled','interrupted'].includes(doc.state)||phase==='opening'&&doc.phases?.full?.reserved)return null;
 const entry=doc.phases?.[phase],draft=entry?.draft;
 return ['queued','running','failed'].includes(entry?.state)&&entry.error_code!=='credential_reflection'&&entry.scope===phase&&entry.attempt_id===doc.attempt_id&&typeof entry.input_revision==='string'&&typeof entry.generation_id==='string'&&draft?.validated===false&&draft.format==='json-draft'&&typeof draft.text==='string'?draft:null;
}
export function acceptWorkflowEvent(job,doc,event,lastSeq){
 if(!currentWorkflow(job,doc)||event.job_id!==job.id||event.workflow_id!==doc.workflow_id||event.attempt_id!==doc.attempt_id||!Number.isSafeInteger(event.seq)||event.seq<=lastSeq)return false;
 if(event.generation_id&&event.generation_id!==doc.phases?.[event.phase]?.generation_id)return false;
 if(event.phase==='opening'&&doc.phases?.opening?.source_expired&&event.type!=='opening_source_changed'&&event.type!=='full_priority')return false;
 if(event.phase==='opening'&&doc.phases?.full?.reserved&&event.type!=='full_priority')return false;
 return true;
}
export function reduceWorkflowEvent(doc,event){
 const next={...doc,phases:{...doc.phases}};
 const update=(phase,change)=>{if(next.phases[phase])next.phases[phase]={...next.phases[phase],...change};};
 if(event.type==='full_priority')update('opening',suppressOpeningDraft(next.phases.opening));
 if(event.type==='opening_source_changed')update('opening',{state:'superseded',source_expired:true,result:null,draft:null,partial_result:null,saved_result:null,saved_result_verified:false});
 if(event.type==='analysis_stage')update(event.phase,{stage:{stage_name:event.stage_name,completed_units:event.completed_units,total_units:event.total_units,level:event.level,pipeline_phase:event.pipeline_phase}});
 if(event.type==='workflow_stopped'||event.type==='opening_source_changed'||event.type==='analysis_failed'&&event.discard_provisional===true){
  for(const phase of event.phase?[event.phase]:Object.keys(next.phases))update(phase,{draft:null});
 }
 if(event.type==='analysis_delta'&&event.provisional===true&&event.validated===false&&event.format==='json-draft'&&typeof event.text==='string'){
  const item=next.phases[event.phase];
  if(item&&['queued','running'].includes(item.state)){
   // GET already contains the accumulated draft. Replayed deltas must not append to it again.
   update(event.phase,{receivedOutput:true});
  }
 }
 // Terminal events are wake-ups only. A formal answer comes from the saved GET document.
 return next;
}
export function workflowIntent(job,configuration,{requestId,correction=false,resume=false,template='summary',detailLevel='medium',budgetApproved=false}={}){
 if(!configuration?.configured||configuration.text_upload_approved!==true||!configuration.destination_fingerprint)throw Error('请先配置分析服务并同意发送文字。');
 if(!requestId)throw Error('缺少本次用户操作标识。');
 if(!['short','medium','long'].includes(detailLevel))throw Error('请选择短、中或长分析档位。');
 return {request_id:requestId,attempt_id:job.asr_attempt_id??null,destination_fingerprint:configuration.destination_fingerprint,
   allow_text_upload:true,budget_approved:budgetApproved,full_template_id:template,correction_enabled:correction===true,detail_level:detailLevel,...(resume?{resume_uncalled_phases:true}:{})};
}
const post=value=>({method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
export async function armWorkflow(request,job,configuration,options){
 const current=await request('/api/settings/analysis');
 if(current.destination_fingerprint!==configuration?.destination_fingerprint)throw Error('分析目的地已变化，请重新确认本任务的文字发送范围。');
 return request(`/api/jobs/${job.id}/analysis-workflow`,post(workflowIntent(job,current,options)));
}
export function correctionView(job,doc,value){
 if(!currentWorkflow(job,doc)||value?.original_immutable!==true||!value.source_digest||value.source_digest!==doc.phases?.correction?.result?.source_digest)return null;
 return value;
}

// Pure API client shared by React and terminal HTTP integration tests. Never triggers a threshold locally.
export function createWorkflowClient({job,request,authorizedFetch,onChange=()=>{},pollMs=700,notifyMs=80}){
 let state={progress:null,workflow:null,corrections:null,error:''},alive=true,pollTimer,streamController,lastSeq=0,refreshing,arming;
 let failures=0,streaming=false,readsStopped=false,actionCounter=0,pendingArm,openingSuppressed=false,mutation=0,readController;
 const discardedDrafts=new Set(),eventStages=new Map();
 let notifyTimer;
 const changed=(immediate=false)=>{
  if(!alive)return;
  if(immediate){clearTimeout(notifyTimer);notifyTimer=null;onChange({...state});return;}
  if(!notifyTimer)notifyTimer=setTimeout(()=>{notifyTimer=null;if(alive)onChange({...state});},notifyMs);
 };
 const report=error=>{if(alive){state={...state,error:error.message||'读取自动分析状态失败。'};changed();}};
 async function refresh(){
  if(!alive)return state;if(refreshing)return refreshing;
  refreshing=(async()=>{
   const version=mutation,controller=new AbortController();readController=controller;
   const timeout=setTimeout(()=>controller.abort(),10000);
   try{
   const [progress,workflow]=await Promise.all([request(`/api/jobs/${job.id}/transcript-progress`,{signal:controller.signal}),request(`/api/jobs/${job.id}/analysis-workflow`,{signal:controller.signal})]);
   if(!alive||version!==mutation)return state;
   if(workflow.armed&&workflow.job_id!==job.id)throw Error('自动分析任务身份不匹配。');
   if(state.workflow?.workflow_id!==workflow.workflow_id){lastSeq=0;openingSuppressed=false;discardedDrafts.clear();eventStages.clear();streamController?.abort();}
   else if(Object.keys(workflow.phases||{}).some(phase=>workflow.phases[phase].generation_id!==state.workflow?.phases?.[phase]?.generation_id))streamController?.abort();
   if(workflow.phases?.full?.reserved)openingSuppressed=true;
   if(openingSuppressed&&workflow.phases?.opening)workflow.phases.opening=suppressOpeningDraft(workflow.phases.opening);
   for(const [phase,item] of Object.entries(workflow.phases||{})){
    const key=`${phase}:${item.generation_id}`;
    workflow.phases[phase]={...item,...(discardedDrafts.has(key)?{draft:null}:{}),...(['queued','running'].includes(item.state)&&eventStages.has(key)?{stage:eventStages.get(key)}:{})};
   }
   state={...state,progress:validProgress(job,progress)?progress:null,workflow,error:''};
   if(currentWorkflow(job,workflow)&&workflow.phases?.correction?.result){
    const corrections=await request(`/api/jobs/${job.id}/corrections`,{signal:controller.signal});
    if(!alive||version!==mutation)return state;state.corrections=correctionView(job,workflow,corrections);
   }else state.corrections=null;
   failures=0;changed();return state;
   }finally{clearTimeout(timeout);if(readController===controller)readController=null;}
  })().finally(()=>{refreshing=null;});
  return refreshing;
 }
 async function poll(){
  if(!alive||readsStopped)return;
  try{await refresh();if(currentWorkflow(job,state.workflow)&&state.workflow.state==='armed')follow();}
  catch(error){report(error);if(++failures>=3){readsStopped=true;return;}}
  if(alive&&(job.state==='queued'||job.state==='running'||state.workflow?.state==='armed'))pollTimer=setTimeout(poll,pollMs);
 }
 async function follow(){
  if(streaming||!authorizedFetch||!alive)return;streaming=true;
  const controller=new AbortController();streamController=controller;
  const timeout=setTimeout(()=>controller.abort(),25000);
  try{
   const response=await authorizedFetch(`/api/jobs/${job.id}/analysis-workflow/events?after_seq=${lastSeq}`,{signal:controller.signal});
   if(!response.ok)throw Error('自动分析事件连接不可用，请重新读取状态。');
   await readEvents(response,event=>{
    if(!alive||controller.signal.aborted||!acceptWorkflowEvent(job,state.workflow,event,lastSeq))return;
    lastSeq=event.seq;if(event.type==='full_priority')openingSuppressed=true;
    if(event.type==='analysis_stage')eventStages.set(`${event.phase}:${event.generation_id}`,{stage_name:event.stage_name,completed_units:event.completed_units,total_units:event.total_units,level:event.level,pipeline_phase:event.pipeline_phase});
    if(event.discard_provisional===true)for(const phase of event.phase?[event.phase]:Object.keys(state.workflow.phases))discardedDrafts.add(`${phase}:${state.workflow.phases[phase]?.generation_id}`);
    state={...state,workflow:reduceWorkflowEvent(state.workflow,event)};changed(event.discard_provisional===true||event.type==='full_priority');refresh().catch(report);
   },controller.signal,{maxEventBytes:131072});
  }catch(error){if(!controller.signal.aborted)report(error);}
  finally{clearTimeout(timeout);streaming=false;if(alive&&!controller.signal.aborted)refresh().catch(report);}
 }
 function resumeReads(){clearTimeout(pollTimer);readsStopped=false;failures=0;return poll();}
 function arm(configuration,{correction=false,resume=false,requestId,template='summary',detailLevel='medium',budgetApproved=false}={}){
  if(arming)return arming;
  // Keep an uncertain request ID until the authoritative GET confirms arming.
  const intent=pendingArm||{requestId:requestId||`${job.id}-${Date.now()}-${++actionCounter}`,correction,resume,template,detailLevel,budgetApproved};pendingArm=intent;
  arming=(async()=>{await refresh();if(state.workflow?.armed&&!intent.resume){pendingArm=null;return state.workflow;}
   const value=await armWorkflow(request,job,configuration,intent);if(alive){mutation++;pendingArm=null;state.workflow=value;changed();await resumeReads();}return value;
  })().catch(error=>{report(error);throw error;}).finally(()=>{arming=null;});return arming;
 }
 async function cancel(){mutation++;const value=await request(`/api/jobs/${job.id}/analysis-workflow/cancel`,post({}));if(alive){mutation++;streamController?.abort();state={...state,workflow:value,corrections:null};changed();await refresh();}return value;}
 async function decide(proposalId,decision){
  if(!state.corrections?.source_digest)throw Error('纠错来源尚未核对，请刷新。');
  mutation++;
  try{const value=await request(`/api/jobs/${job.id}/corrections/${encodeURIComponent(proposalId)}/decision`,post({decision,source_digest:state.corrections.source_digest}));
   if(alive){mutation++;state={...state,corrections:correctionView(job,state.workflow,value)};changed();}return value;
  }catch(error){await refresh().catch(report);report(error);throw error;}
 }
 return {read:()=>state,refresh,start:resumeReads,arm,cancel,decide,updateJob(value){if(value?.id===job.id&&value.asr_attempt_id===job.asr_attempt_id)job=value;},dispose(){alive=false;clearTimeout(pollTimer);clearTimeout(notifyTimer);streamController?.abort();readController?.abort();}};
}
