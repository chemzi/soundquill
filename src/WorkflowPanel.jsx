import React,{useRef,useState} from 'react';
import WorkflowContent from './WorkflowContent.js';
import {currentWorkflow,phaseResult,phaseStates} from './workflow-client.js';
import {nearLatest} from './analysis-reader-state.js';
import {workflowStates,phaseFailure} from './workflow-failure.js';
import SummaryLengthControl from './SummaryLengthControl.js';
import KnowledgePane,{workflowKnowledgeKey} from './KnowledgePane.js';
import './reader-design.css';

export function WorkflowConsent({destination,enabled,correction,onEnabled,onCorrection,detailLevel='medium',onDetailLevel}){
 const ready=destination?.configured&&destination.text_upload_approved===true;
 return <div className="workflow-consent">
  <label><input type="checkbox" checked={enabled} disabled={!ready} onChange={e=>onEnabled(e.target.checked)}/>自动分析本任务：开篇初判与全文分析</label>
  {enabled&&<><WorkflowDestination destination={destination}/>{onDetailLevel&&<SummaryLengthControl value={detailLevel} onChange={onDetailLevel}/>}
   <label><input type="checkbox" checked={correction} onChange={e=>onCorrection(e.target.checked)}/>完成后提出纠错建议（额外请求，逐条确认）</label></>}
  {!ready&&<p>请先在“分析服务”配置 API 并同意文字发送；可继续仅做本地转写。</p>}
 </div>;
}
function WorkflowDestination({destination}){
 return <details className="workflow-destination"><summary>本任务分析服务</summary><p><strong>{destination?.base_url}</strong> · {destination?.model}</p><p>使用“分析服务”中已保存的文字发送授权与资源设置。</p></details>;
}
export default function WorkflowPanel({job,value,destination,seek}){
 const [correction,setCorrection]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[unseen,setUnseen]=useState(false);
 const [detailLevel,setDetailLevel]=useState('medium');
 const [knowledgeOwner,setKnowledgeOwner]=useState(null);
 const lock=useRef(false),log=useRef(null),following=useRef(true),lastResult=useRef(null);
 const doc=value.workflow,valid=currentWorkflow(job,doc),canResume=['superseded','interrupted','budget_required'].includes(doc?.state)&&!doc?.phases?.full?.reserved;
 const canArm=!doc?.armed||canResume;
 const defaultKnowledgeKey=valid?workflowKnowledgeKey(doc,phaseResult(job,doc,'full')?'full':'opening'):'pending';
 const activeKnowledgeKey=knowledgeOwner&&valid&&['full','opening'].some(phase=>knowledgeOwner===workflowKnowledgeKey(doc,phase)||knowledgeOwner.startsWith(`${workflowKnowledgeKey(doc,phase)}:partial:`))?knowledgeOwner:defaultKnowledgeKey;
 const ready=destination?.configured&&destination.text_upload_approved===true;
 const published=valid?['full','opening'].map(phase=>{const entry=doc.phases?.[phase];return entry?.state==='completed'&&entry.result?entry.generation_id:'';}).join(':'):'';
 React.useLayoutEffect(()=>{if(published!==lastResult.current){if(following.current&&log.current)log.current.scrollTop=0;else setUnseen(true);lastResult.current=published;}},[published]);
 async function action(run){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{await run();}catch(e){setError(e.message);}finally{lock.current=false;setBusy(false);}}
 return <section className="analysis-panel workflow-panel reader-designed" aria-label="自动分析与阅读">
  <div className="analysis-heading"><h2>开篇与全文分析</h2></div>
  {(error||value.error)&&<p role="alert" className="alert">{error||value.error}</p>}
  <KnowledgePane activeKey={activeKnowledgeKey} onActivate={setKnowledgeOwner}>
  <div className="chat-history" ref={log} tabIndex={0} aria-label="自动分析回答阅读区" onScroll={()=>{following.current=nearLatest(log.current);if(following.current)setUnseen(false);}}>
   <WorkflowContent job={job} workflow={doc} seek={seek} loadDiagnosticPoint={value.readDiagnosticPoint} onKnowledgeBrowse={setKnowledgeOwner}/>
   {valid&&value.corrections?.proposals?.length>0&&<section aria-label="待核对纠错建议"><h3>纠错建议</h3><p>核对后逐条接受，原转写仍保留。</p>
    {value.corrections.proposals.map(proposal=><div className="correction-proposal" key={proposal.proposal_id}><p>{proposal.after}<span className="correction-original">［原文：{proposal.before}］</span></p><p>{proposal.reason}</p><small>{proposal.risk} · {proposal.status} · <button className="text-action" onClick={()=>seek(Number.isFinite(proposal.time_range?.start)?proposal.time_range.start:proposal.segment_id)}>查看原文</button></small>
     {proposal.evidence?.map((item,index)=><p className="notice" key={index}>原文依据：{item.quote}</p>)}
     <div><button className="select" disabled={busy||proposal.status==='accepted'} onClick={()=>action(()=>value.decide(proposal.proposal_id,'accepted'))}>接受建议</button><button className="select" disabled={busy||proposal.status==='rejected'} onClick={()=>action(()=>value.decide(proposal.proposal_id,'rejected'))}>{proposal.status==='accepted'?'撤回并恢复原文':'拒绝建议'}</button></div>
    </div>)}
   </section>}
   {valid&&doc.phases?.correction&&<p className="notice">纠错建议：{doc.state==='completed_with_failure'&&doc.phases.correction.state==='pending'?'前序阶段失败，未启动':phaseStates[doc.phases.correction.state]||'等待核对'}。{phaseFailure(doc.phases.correction)?.reason}</p>}
  </div>
  {unseen&&<button className="select latest-answer" onClick={()=>{log.current.scrollTop=0;following.current=true;setKnowledgeOwner(null);setUnseen(false);}}>结果已更新 · 回到最新分析</button>}
  </KnowledgePane>
  <div className="workflow-controls">
   <p role="status">{doc?.armed?(doc.state==='budget_required'?'正文超过十万字，等待预算确认':workflowStates[doc.state])||'自动阶段状态待核':'自动分析未开启'}</p>
   {canArm&&['queued','running','completed'].includes(job.state)&&<><WorkflowDestination destination={destination}/><SummaryLengthControl value={detailLevel} onChange={setDetailLevel} disabled={busy}/>{!ready&&<p>请先在“分析服务”配置 API 并同意文字发送。</p>}<label><input type="checkbox" checked={correction} disabled={!ready||busy} onChange={e=>setCorrection(e.target.checked)}/>全文完成后提出纠错建议（额外请求，仍需逐条确认）</label><button className="select" disabled={!ready||busy} onClick={()=>action(()=>{const count=(job.transcript?.segments||[]).reduce((n,s)=>n+[...s.text].filter(c=>!(/\s/u).test(c)).length,0);if(count>100000&&!window.confirm(`正文 ${count} 个非空白字符，超过十万字。价格未知，是否继续分析？`))return;return value.arm(destination,{correction,resume:canResume,template:'summary',detailLevel,budgetApproved:count>100000});})}>{canResume?'绑定当前任务的未调用阶段':'开启本任务自动分析'}</button></>}
   {valid&&doc.state==='armed'&&<button className="select" disabled={busy} onClick={()=>action(value.cancel)}>停止自动分析（不停止转写）</button>}
   <details><summary>流程与连接诊断</summary><p>{job.input_source?.kind==='text'?'已有字幕或文本直接分析，不经过音频提取或 ASR。':'稳定原文按已确认的 ASR 块累积，开篇仅概括开头部分。'} 稳定原文 {value.progress?.stable_char_count??0} 字。</p><button className="text-action" disabled={busy} onClick={()=>action(value.refresh)}>重新读取状态（不重发分析）</button></details>
  </div>
 </section>;
}
