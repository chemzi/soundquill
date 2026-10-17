import React,{useRef,useState} from 'react';
import WorkflowContent from './WorkflowContent.js';
import {currentWorkflow,phaseStates} from './workflow-client.js';
import {nearLatest} from './analysis-reader-state.js';
import {workflowStates,phaseFailure} from './workflow-failure.js';

export function WorkflowConsent({destination,enabled,correction,onEnabled,onCorrection}){
 const ready=destination?.configured&&destination.text_upload_approved===true;
 return <div className="workflow-consent">
  <label><input type="checkbox" checked={enabled} disabled={!ready} onChange={e=>onEnabled(e.target.checked)}/>自动分析本任务：开篇初判与全文分析</label>
  {enabled&&<><WorkflowDestination destination={destination}/>
   <label><input type="checkbox" checked={correction} onChange={e=>onCorrection(e.target.checked)}/>完成全文后提出纠错建议（额外请求，均需我确认）</label></>}
  {!ready&&<p>请先在“分析服务”配置 API 并同意文字发送；可继续仅做本地转写。</p>}
 </div>;
}
function WorkflowDestination({destination}){
 return <><p>本任务文字将发送到 <strong>{destination?.base_url}</strong> · {destination?.model}；可能产生费用，音视频留在本机。</p><details><summary>请求与资源详情</summary><p>资源限制不是费用预算。未设置输出 token 上限时，输出费用上界未知。按来源块限制请求次数，合并前检查实际大小，超限不补发压缩请求或自动重试。</p></details></>;
}
export default function WorkflowPanel({job,value,destination,seek}){
 const [correction,setCorrection]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[unseen,setUnseen]=useState(false);
 const lock=useRef(false),log=useRef(null),following=useRef(true),lastResult=useRef(null);
 const doc=value.workflow,valid=currentWorkflow(job,doc),canResume=['superseded','interrupted'].includes(doc?.state)&&!doc?.phases?.full?.reserved;
 const canArm=!doc?.armed||canResume;
 const ready=destination?.configured&&destination.text_upload_approved===true;
 const published=valid?['full','opening'].map(phase=>{const entry=doc.phases?.[phase];return entry?.state==='completed'&&entry.result?entry.generation_id:'';}).join(':'):'';
 React.useLayoutEffect(()=>{if(published!==lastResult.current){if(following.current&&log.current)log.current.scrollTop=0;else setUnseen(true);lastResult.current=published;}},[published]);
 async function action(run){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{await run();}catch(e){setError(e.message);}finally{lock.current=false;setBusy(false);}}
 return <section className="analysis-panel workflow-panel" aria-label="自动分析与阅读">
  <div className="analysis-heading"><h2>开篇与全文分析</h2>{job.input_boundary_policy==='pause-safe-v1'&&<p>停顿切分实验：转写全部完成后发布原文，期间不提供开篇初判。</p>}</div>
  {(error||value.error)&&<p role="alert" className="alert">{error||value.error}</p>}
  <div className="chat-history" ref={log} tabIndex={0} aria-label="自动分析回答阅读区" onScroll={()=>{following.current=nearLatest(log.current);if(following.current)setUnseen(false);}}>
   <WorkflowContent job={job} workflow={doc} seek={seek} loadDiagnosticPoint={value.readDiagnosticPoint}/>
   {valid&&value.corrections?.proposals?.length>0&&<section aria-label="待核对纠错建议"><h3>纠错建议 · 原文不变</h3><p>引用匹配只证明来源存在，不证明纠错正确。人名、数字和无充分证据的改动请谨慎核对。</p>
    {value.corrections.proposals.map(proposal=><div className="correction-proposal" key={proposal.proposal_id}><p>{proposal.after}<span className="correction-original">［原文：{proposal.before}］</span></p><p>{proposal.reason}</p><small>{proposal.risk} · {proposal.status} · <button className="text-action" onClick={()=>seek(Number.isFinite(proposal.time_range?.start)?proposal.time_range.start:proposal.segment_id)}>查看原文</button></small>
     {proposal.evidence?.map((item,index)=><p className="notice" key={index}>原文依据：{item.quote}</p>)}
     <div><button className="select" disabled={busy||proposal.status==='accepted'} onClick={()=>action(()=>value.decide(proposal.proposal_id,'accepted'))}>接受到展示层</button><button className="select" disabled={busy||proposal.status==='rejected'} onClick={()=>action(()=>value.decide(proposal.proposal_id,'rejected'))}>{proposal.status==='accepted'?'撤回并恢复原文':'拒绝建议'}</button></div>
    </div>)}
   </section>}
   {valid&&doc.phases?.correction&&<p className="notice">纠错建议：{doc.state==='completed_with_failure'&&doc.phases.correction.state==='pending'?'前序阶段失败，未启动':phaseStates[doc.phases.correction.state]||'等待核对'}；所有改动均需显式接受。{phaseFailure(doc.phases.correction)?.reason}</p>}
  </div>
  {unseen&&<button className="select latest-answer" onClick={()=>{log.current.scrollTop=0;following.current=true;setUnseen(false);}}>结果已更新 · 回到最新分析</button>}
  <div className="workflow-controls">
   <p role="status">{doc?.armed?workflowStates[doc.state]||'自动阶段状态待核':'自动分析未开启'} · {job.input_boundary_policy==='pause-safe-v1'&&job.state!=='completed'?'实验无增量，等待最终全文':<>稳定原文 {value.progress?.stable_char_count??0} 字</>}</p>
   {canArm&&['queued','running','completed'].includes(job.state)&&<><WorkflowDestination destination={destination}/>{!ready&&<p>请先在“分析服务”配置 API 并同意文字发送。</p>}<label><input type="checkbox" checked={correction} disabled={!ready||busy} onChange={e=>setCorrection(e.target.checked)}/>全文完成后提出纠错建议（额外请求，仍需逐条确认）</label><button className="select" disabled={!ready||busy} onClick={()=>action(()=>value.arm(destination,{correction,resume:canResume,template:'summary'}))}>{canResume?'绑定当前任务的未调用阶段':'开启本任务自动分析'}</button></>}
   {valid&&doc.state==='armed'&&<button className="select" disabled={busy} onClick={()=>action(value.cancel)}>停止自动分析（不停止转写）</button>}
   <details><summary>流程与连接诊断</summary><p>{job.input_source?.kind==='text'?'已有字幕或文本直接分析，不经过音频提取或 ASR。':'稳定原文按已保存的完整 ASR 块更新，不是逐字原生流式。'}</p><button className="text-action" disabled={busy} onClick={()=>action(value.refresh)}>重新读取状态（不重发分析）</button></details>
  </div>
 </section>;
}
