import React,{useRef,useState} from 'react';
import WorkflowContent from './WorkflowContent.js';
import {currentWorkflow,phaseResult,phaseStates} from './workflow-client.js';
import {nearLatest} from './analysis-reader-state.js';
import {workflowStates,phaseFailure} from './workflow-failure.js';
import SummaryLengthControl from './SummaryLengthControl.js';
import KnowledgePane,{workflowKnowledgeKey} from './KnowledgePane.js';
import {bilingual as b,t} from './i18n/index.js';

const statesEn={armed:'Automatic analysis is on',completed:'Automatic analysis finished',completed_with_failure:'Some automatic stages failed',cancelled:'Automatic analysis stopped',superseded:'The source changed, so the old stages stopped',interrupted:'Automatic analysis was interrupted'};
const phasesEn={pending:'Waiting for source',queued:'Queued',running:'Generating',completed:'Saved',failed:'Failed',cancelled:'Stopped',superseded:'Replaced by newer source',skipped:'Skipped',interrupted:'Connection interrupted'};
const phaseLabel=state=>b(phaseStates[state]||'等待核对',phasesEn[state]||'Awaiting verification');
export function WorkflowConsent({destination,enabled,correction,onEnabled,onCorrection,detailLevel='medium',onDetailLevel}){
 const ready=destination?.configured&&destination.text_upload_approved===true;
 return <div className="workflow-consent">
  <label><input type="checkbox" checked={enabled} disabled={!ready} onChange={e=>onEnabled(e.target.checked)}/>{b("自动分析本任务：开篇初判与全文分析","Analyze the opening and full source automatically")}</label>
  {enabled&&<><WorkflowDestination destination={destination}/>{onDetailLevel&&<SummaryLengthControl value={detailLevel} onChange={onDetailLevel}/>}
   <label><input type="checkbox" checked={correction} onChange={e=>onCorrection(e.target.checked)}/>{b("完成后提出纠错建议（额外请求，逐条确认）","Suggest corrections after analysis (extra requests, review each suggestion)")}</label></>}
  {!ready&&<p>{b("请先在设置中配置 API 并同意文字发送。你仍可继续本地转写。","Set up AI and allow text sending in Settings. Local transcription is available either way.")}</p>}
 </div>;
}
function WorkflowDestination({destination}){
 return <details className="workflow-destination"><summary>{b("本任务分析服务","Provider for this document")}</summary><p><strong>{destination?.base_url}</strong> · {destination?.model}</p><p>{b("使用设置中保存的文字发送授权与资源限制。","Uses the text permission and resource limits saved in Settings.")}</p></details>;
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
 return <section className="analysis-panel workflow-panel reader-designed" aria-label={b("自动分析与阅读","Automatic analysis and reading")}>
  <div className="analysis-heading"><h2>{b("开篇与全文分析","Opening and full-source analysis")}</h2></div>
  {(error||value.error)&&<p role="alert" className="alert">{error||value.error}</p>}
  <KnowledgePane activeKey={activeKnowledgeKey} onActivate={setKnowledgeOwner}>
  <div className="chat-history" ref={log} tabIndex={0} aria-label={b("自动分析回答阅读区","Automatic analysis answers")} onScroll={()=>{following.current=nearLatest(log.current);if(following.current)setUnseen(false);}}>
   <WorkflowContent job={job} workflow={doc} seek={seek} loadDiagnosticPoint={value.readDiagnosticPoint} onKnowledgeBrowse={setKnowledgeOwner}/>
   {valid&&value.corrections?.proposals?.length>0&&<section aria-label={b("待核对纠错建议","Suggested corrections to review")}><h3>{t("drawer.workflow.corrections")}</h3><p>{b("核对后逐条接受，原转写仍保留。","Review suggestions one at a time. The original transcript is kept.")}</p>
    {value.corrections.proposals.map(proposal=><div className="correction-proposal" key={proposal.proposal_id}><p>{proposal.after}<span className="correction-original">{b(`［原文：${proposal.before}］`,` [Original: ${proposal.before}]`)}</span></p><p>{proposal.reason}</p><small>{proposal.risk} · {proposal.status} · <button className="text-action" onClick={()=>seek(Number.isFinite(proposal.time_range?.start)?proposal.time_range.start:proposal.segment_id)}>{t("reader.jumpToSource")}</button></small>
     {proposal.evidence?.map((item,index)=><p className="notice" key={index}>{b("原文依据：","Source: ")}{item.quote}</p>)}
     <div><button className="select" disabled={busy||proposal.status==='accepted'} onClick={()=>action(()=>value.decide(proposal.proposal_id,'accepted'))}>{b("接受建议","Accept correction")}</button><button className="select" disabled={busy||proposal.status==='rejected'} onClick={()=>action(()=>value.decide(proposal.proposal_id,'rejected'))}>{proposal.status==='accepted'?b('撤回并恢复原文','Undo and restore original'):b('拒绝建议','Reject correction')}</button></div>
    </div>)}
   </section>}
   {valid&&doc.phases?.correction&&<p className="notice">{t('drawer.workflow.corrections')} · {doc.state==='completed_with_failure'&&doc.phases.correction.state==='pending'?b('前序阶段失败，未启动','An earlier stage failed, so corrections did not start'):phaseLabel(doc.phases.correction.state)} {phaseFailure(doc.phases.correction)?.reason}</p>}
  </div>
  {unseen&&<button className="select latest-answer" onClick={()=>{log.current.scrollTop=0;following.current=true;setKnowledgeOwner(null);setUnseen(false);}}>{b("结果已更新 · 回到最新分析","Results updated · Go to latest")}</button>}
  </KnowledgePane>
  <div className="workflow-controls">
   <p role="status">{doc?.armed?doc.state==='budget_required'?b('正文超过十万字，等待预算确认','More than 100,000 characters. Awaiting budget confirmation.'):b(workflowStates[doc.state]||'自动阶段状态待核',statesEn[doc.state]||'Automatic analysis status is unverified'):b('自动分析未开启','Automatic analysis is off')}</p>
   {canArm&&['queued','running','completed'].includes(job.state)&&<><WorkflowDestination destination={destination}/><SummaryLengthControl value={detailLevel} onChange={setDetailLevel} disabled={busy}/>{!ready&&<p>{b("请先在设置中配置 API 并同意文字发送。","Set up AI and allow text sending in Settings.")}</p>}<label><input type="checkbox" checked={correction} disabled={!ready||busy} onChange={e=>setCorrection(e.target.checked)}/>{b("全文完成后提出纠错建议（额外请求，仍需逐条确认）","Suggest corrections after full analysis (extra requests, review each suggestion)")}</label><button className="select" disabled={!ready||busy} onClick={()=>action(()=>{const count=(job.transcript?.segments||[]).reduce((n,s)=>n+[...s.text].filter(c=>!(/\s/u).test(c)).length,0);if(count>100000&&!window.confirm(b(`正文 ${count} 个非空白字符，超过十万字。价格未知，是否继续分析？`,`The document has ${count} non-whitespace characters, above 100,000. Charges are unknown. Continue with analysis?`)))return;return value.arm(destination,{correction,resume:canResume,template:'summary',detailLevel,budgetApproved:count>100000});})}>{canResume?b('绑定当前任务的未调用阶段','Resume stages that have not started'):b('开启本任务自动分析','Enable automatic analysis for this document')}</button></>}
   {valid&&doc.state==='armed'&&<button className="select" disabled={busy} onClick={()=>action(value.cancel)}>{b("停止自动分析（不停止转写）","Stop analysis and keep transcribing")}</button>}
   <details><summary>{b("流程与连接诊断","Workflow and connection details")}</summary><p>{job.input_source?.kind==='text'?b('已有字幕或文本直接分析，不经过音频提取或 ASR。','The app analyzes imported subtitles or text directly.'):b('稳定原文按已确认的 ASR 块累积，开篇仅概括开头部分。','Confirmed transcription chunks accumulate as the stable source. Pre-analysis covers the opening only.')} {b(`稳定原文 ${value.progress?.stable_char_count??0} 字。`,`${value.progress?.stable_char_count??0} characters of confirmed source.`)}</p><button className="text-action" disabled={busy} onClick={()=>action(value.refresh)}>{b("重新读取状态（不重发分析）","Refresh saved status")}</button></details>
  </div>
 </section>;
}
