import React,{useMemo,useRef,useState} from 'react';
import AnalysisContent from './AnalysisContent.js';
import {phaseResult,phasePartial,phaseDraft,phaseNames,phaseStates,currentWorkflow} from './workflow-client.js';
import {countProgress} from './progress-view.js';
import {analysisStageLabel} from './analysis-consent.js';
import {phaseFailure} from './workflow-failure.js';
import UnderstandingView from './UnderstandingView.js';
import {workflowKnowledgeKey} from './KnowledgePane.js';
import SourceReferenceText,{useSourceLocatorLabel} from './SourceReferenceText.js';
import {bilingual as b,t} from './i18n/index.js';
const h=React.createElement;
const diagnosticReasons={invalid_analysis_structure:'回答结构无效',invalid_claim:'要点文字无效',missing_citations:'缺少来源引用',citation_limit:'引用数量超过保护上限',invalid_uncertainty:'不确定性说明无效',missing_uncertainty:'资料不足但缺少说明',invalid_citation:'引用结构无效',unknown_segment:'指定来源段不存在',invalid_quote:'引文文字无效',quote_mismatch:'引文与指定来源不一致',scope_mismatch:'引用超出本次请求来源范围',merge_citation_mismatch:'引用不在允许合并的已核对范围中',source_snapshot_missing:'缺少当时的来源快照',source_digest_mismatch:'来源身份不一致',response_missing:'没有可核对的原始回答',invalid_output_json:'原始回答不是完整有效 JSON',credential_reflection:'内容受凭据保护，不能展示',diagnostic_detail_limit:'部分详情超过诊断容量限制',generation_diagnostic_limit:'部分详情超过本轮诊断容量限制',completion_unknown:'缺少回答结束证据',call_scope_unknown:'本次请求覆盖范围未知',plan_identity_unknown:'原分析计划身份未知'};
const diagnosticEn={invalid_analysis_structure:'Invalid answer structure',invalid_claim:'Invalid claim text',missing_citations:'Missing source citations',citation_limit:'Citation limit exceeded',invalid_uncertainty:'Invalid uncertainty note',missing_uncertainty:'The answer lacks an uncertainty note',invalid_citation:'Invalid citation structure',unknown_segment:'Source segment not found',invalid_quote:'Invalid quotation',quote_mismatch:'Quotation does not match its source',scope_mismatch:'Citation is outside the request scope',merge_citation_mismatch:'Citation is outside the verified merge sources',source_snapshot_missing:'Original source snapshot is missing',source_digest_mismatch:'Source identity mismatch',response_missing:'Original answer is missing',invalid_output_json:'Original answer is not complete, valid JSON',credential_reflection:'Content was withheld by credential protection',diagnostic_detail_limit:'Some details exceed the diagnostic size limit',generation_diagnostic_limit:'Some details exceed this request’s diagnostic limit',completion_unknown:'Completion evidence is missing',call_scope_unknown:'Request coverage is unknown',plan_identity_unknown:'Original analysis plan is unknown'};
const diagnosticReason=code=>b(diagnosticReasons[code]||'该项未通过核对，具体原因未知',diagnosticEn[code]||'This item could not be verified. The reason is unknown.');
const phaseTitle=phase=>b(phaseNames[phase],({opening:'Opening analysis',full:'Full-source analysis',correction:'Corrections'})[phase]);
const phaseLabel=state=>b(phaseStates[state]||'状态待核',({pending:'Waiting for source',queued:'Queued',running:'Writing',completed:'Saved',failed:'Failed',cancelled:'Stopped',superseded:'Superseded',skipped:'Skipped',interrupted:'Interrupted'})[state]||'Status unverified');
const stageLabel=stage=>b(analysisStageLabel(stage),({waiting_gpu:'Waiting for AI',waiting_api:'Waiting for AI',generating:'Writing answer',chunk_analysis:'Analyzing chunks',merge:'Combining verified notes',validating:'Checking sources',saving:'Saving result'})[stage?.stage_name]||'Analyzing');
const indexLabel=value=>Number.isSafeInteger(value)&&value>=0?value:b('未知','Unknown');
function LocatorButton({citation,seek}){
 const label=useSourceLocatorLabel();
 const locator=citation?.source_locator;
 if(!locator||typeof locator.segment_id!=='string'||!locator.segment_id||!seek)return null;
 return h('button',{className:'citation',onClick:()=>seek(Number.isFinite(locator.start)&&locator.start>=0?locator.start:locator.segment_id)},t('reader.jumpToSource')+' ',label(citation));
}
export function CitationDiagnostics({report,seek,showMatched=true,loadPoint,rawDraft}){
 const [details,setDetails]=useState({}),[busy,setBusy]=useState(null),[error,setError]=useState(''),[requested,setRequested]=useState({});
 const identity=report?.identity||{},reportKey=JSON.stringify([identity.generation_id,identity.call_index,report?.response?.sha256,report?.source_binding?.digest]);
 const current=useRef(reportKey);current.current=reportKey;
 const originals=(report?.status==='unavailable'?[]:Array.isArray(report?.points)?report.points:[]).filter(point=>point&&typeof point==='object');
 const expanded=report?.status==='unavailable'?{}:details[reportKey]||{};
 const points=[...originals.map(point=>expanded[point.index]||point),...Object.values(expanded).filter(point=>!originals.some(item=>item.index===point.index))];
 const matched=points.filter(point=>point.status==='matched'),failed=points.filter(point=>point.status!=='matched');
 const completion=report?.response?.completion,scope=report?.response?.scope;
 const matchedResult=useMemo(()=>({points:matched.map(point=>({claim:point.claim,citations:(point.citations||[]).filter(citation=>citation.status==='matched').map(citation=>{
  const locator=citation.source_locator,located=typeof locator?.segment_id==='string'&&!!locator.segment_id;
  return {...citation,segment_id:located?locator.segment_id:undefined,start:located&&Number.isFinite(locator.start)&&locator.start>=0?locator.start:undefined,end:located&&Number.isFinite(locator.end)&&locator.end>=0?locator.end:undefined};
 })})),uncertainty:typeof report?.uncertainty==='string'?report.uncertainty:''}),[report,details[reportKey]]);
 if(!report)return null;
 if(report.schema_version!==1)return h('details',{className:'source-details'},h('summary',null,b('来源与生成详情','Source and generation details')),h('p',{className:'notice'},b('引用诊断版本不可用，不能据此认定回答完成。','Citation diagnostics for this version are unavailable. Completion remains unverified.')));
 async function readPoint(index){
  if(!loadPoint||busy!==null)return;const expected=current.current;setBusy(index);setError('');
  try{const value=await loadPoint(index,identity.call_index);if(current.current!==expected)return;
   const same=value?.schema_version===1&&['generation_id','call_index','response_sha256','source_snapshot_digest'].every(key=>identity[key]==null||value.identity?.[key]===identity[key])&&(!report.response?.sha256||value.response?.sha256===report.response.sha256)&&(!report.source_binding?.digest||value.source_binding?.digest===report.source_binding.digest);
   const point=value?.points?.find(item=>item.index===index);
   if(!same||!point)throw Error('unavailable');
   // Keep only the currently requested bounded detail, rather than accumulating every point.
   setDetails({[expected]:{[index]:point}});
  }catch{if(current.current===expected)setError(b('此项详细诊断暂不可用；原记录和分析状态保持。','Detailed diagnostics are unavailable. The original record and analysis status are kept.'));}finally{setBusy(null);}
 }
 const omitted=Array.isArray(report.omitted_point_ranges)?report.omitted_point_ranges:[];
 return h('section',{className:'partial-results citation-diagnostics','aria-label':b('指定来源引用诊断','Source citation diagnostics')},
  showMatched&&h(React.Fragment,null,
   (completion!=='complete'||scope!=='full')&&h('p',{className:'notice',role:'status'},completion==='incomplete'?b('回答尚未完成','The answer is incomplete'):completion==='complete'?b('仅保留部分来源内容','Partial source only'):b('回答完整性待核','Answer completeness unverified'),scope==='source-chunk'?b(' · 仅为一个分块',' · One chunk only'):''),
   matched.length>0&&h(UnderstandingView,{result:matchedResult,seek,scope:['full','source-chunk'].includes(scope)?'partial':'unknown',label:b('保留的要点','Saved points'),diagnostic:true})),
  h('details',{className:'source-details'},h('summary',null,b('来源与生成详情','Source and generation details')),
  h('h4',null,report.status==='unavailable'?b('引用诊断暂不可用','Citation diagnostics unavailable'):matched.length?b('指定来源引用匹配的部分内容','Partial content with matching source citations'):b('指定来源引用诊断','Source citation diagnostics')),
  h('p',{className:'notice'},b('引用匹配只说明引文与指定来源一致，不证明观点正确，也不改变原分析状态。','Matched citations agree with the quoted source. Review the claims independently. The original analysis status is kept.')),
  h('p',{role:'status'},completion==='complete'?b('回答结束证据：已完整接收。','Completion evidence: the full response was received.'):completion==='incomplete'?b('回答尚未完成；以下仅为已接收内容。','The answer is incomplete. Only received content is shown.'):b('回答结束证据未知，不能认定全文已完成。','Response completion is unverified.'),scope==='source-chunk'?b(' 来源范围仅为一个分块。',' Source scope: one chunk.'):scope==='full'?b(' 核对来源为全文；这不代表生成已完成。',' Source scope: full text. Check completion separately.'):b(' 本次请求覆盖范围未知。',' Request coverage is unknown.')),
  report.details_omitted_reason&&h('p',{className:'notice'},diagnosticReason(report.details_omitted_reason),b('；总计数保留，可按原索引读取单项。','. Totals are kept. Read one item by its original index.')),
  Number.isSafeInteger(report.counts?.points_total)&&h('p',null,b(`引用匹配 ${report.counts.points_matched??0}/${report.counts.points_total} 项；未通过 ${report.counts.points_failed??0} 项。`,`${report.counts.points_matched??0}/${report.counts.points_total} citations matched. ${report.counts.points_failed??0} did not match.`)),
  ...matched.map((point,index)=>h('p',{key:`matched-${point.index??index}`},b(`原索引 ${indexLabel(point.index,index)} · 指定来源引用匹配`,`Original index ${indexLabel(point.index,index)} · Source citation matched`))),
  ...failed.map((point,index)=>h('div',{key:`failed-${point.index??index}`},h('h4',null,b(`未通过引用匹配 · 原索引 ${indexLabel(point.index,index)}`,`Citation did not match · Original index ${indexLabel(point.index,index)}`)),typeof point.claim==='string'&&h('details',null,h('summary',null,b('查看尚未验证的要点','View unverified point')),h(AnalysisContent,{text:point.claim})),
   point.reason&&h('p',null,diagnosticReason(point.reason)),
   ...(Array.isArray(point.issues)?point.issues:[]).map((code,i)=>h('p',{key:`point-issue-${i}`},diagnosticReason(code))),
    ...(point.citations||[]).filter(citation=>citation.status!=='matched').map((citation,i)=>h('div',{key:i},h('p',null,b(`引用原索引 ${indexLabel(citation.index,i)} · ${diagnosticReason(citation.reason)} · 来源段：`,`Citation index ${indexLabel(citation.index,i)} · ${diagnosticReason(citation.reason)} · Segment: `),h(SourceReferenceText,{text:typeof citation.segment_id==='string'?citation.segment_id:b('未知','Unknown')})),h(LocatorButton,{citation,seek}),h('details',null,h('summary',null,b('查看未匹配引文','View unmatched quotation')),h('pre',null,typeof citation.quote==='string'?citation.quote:b('（缺少有效引文）','(No valid quotation)'))))),
   !(point.citations||[]).length&&!point.reason&&!(Array.isArray(point.issues)&&point.issues.length)&&h('p',null,b('缺少有效引用或详细诊断，不能认定通过。','Valid citations or detailed diagnostics are missing.')))),
  ...omitted.map((range,index)=>{
   if(!Number.isSafeInteger(range.start_index)||!Number.isSafeInteger(range.end_index)||range.end_index<=range.start_index)return null;
   const key=`${reportKey}:${index}`,selected=requested[key]??range.start_index,valid=String(selected).trim()!==''&&Number.isSafeInteger(Number(selected))&&Number(selected)>=range.start_index&&Number(selected)<range.end_index;
   return h('div',{key:`omitted-${index}`},h('p',null,b(`省略的要点原索引范围：[${range.start_index}, ${range.end_index})`,`Omitted original point indices: [${range.start_index}, ${range.end_index})`)),loadPoint&&h(React.Fragment,null,h('label',null,b('要读取的原索引','Original index to read'),h('input',{type:'number',min:range.start_index,max:range.end_index-1,step:1,value:selected,onChange:event=>setRequested(previous=>({...previous,[key]:event.target.value}))})),h('button',{className:'select',disabled:busy!==null||!valid,onClick:()=>readPoint(Number(selected))},busy===Number(selected)?b('正在本机读取…','Reading locally…'):b('读取此项诊断（不发送）','Read this diagnostic locally'))));
  }),
  ...points.filter(point=>point.details_omitted_reason||point.omitted_citation_ranges?.length).map((point,index)=>h('div',{key:`detail-${point.index??index}`},h('p',null,b(`原索引 ${indexLabel(point.index,index)} 的部分引用详情未包含。`,`Some citation details are omitted for index ${indexLabel(point.index,index)}.`)),loadPoint&&h('button',{className:'select',disabled:busy!==null,onClick:()=>readPoint(point.index)},busy===point.index?b('正在本机读取…','Reading locally…'):b(`读取原索引 ${point.index} 的完整诊断（不发送）`,`Read full diagnostics for index ${point.index} locally`)))),
  ...(Array.isArray(report.issues)?report.issues:[]).map((code,index)=>h('p',{className:'notice',key:`issue-${index}`},diagnosticReason(code))),
  !showMatched&&typeof report.uncertainty==='string'&&report.uncertainty&&h('p',{className:'notice'},report.uncertainty),
  typeof rawDraft==='string'&&rawDraft&&h('details',{className:'draft'},h('summary',null,b('原始回答 · 尚未核对来源、可能仅覆盖一个分块','Raw answer · Sources unchecked, may cover one chunk')),h('pre',null,rawDraft)),error&&h('p',{role:'status'},error)));
}
export function VerifiedPartial({value,seek,knowledgeOwner}){
 return h('section',{className:'partial-results','aria-label':b('尚未完成的分析结果','Partial analysis results')},
  h('p',{className:'notice',role:'status'},b(`全文分析尚未完成 · 已保留 ${value.completed_source_chunks}/${value.total_source_chunks} 块`,`Full analysis is incomplete · ${value.completed_source_chunks}/${value.total_source_chunks} chunks saved`)),
   ...value.verified_reports.map((report,index)=>h(UnderstandingView,{key:index,result:report,seek,scope:'partial',label:b('已保留的要点','Saved points'),knowledgeKey:`${knowledgeOwner}:partial:${index}`})));
}
export function CorrectionParts({segment,view}){
 const row=view?.find(item=>item.segment_id===segment.segment_id&&item.original_text===segment.text);
 if(!row||!Array.isArray(row.parts))return segment.text;
 return h(React.Fragment,null,...row.parts.map((part,index)=>part.type==='correction'?h('span',{key:index,title:part.reason},
  part.text,h('span',{className:'correction-original'},b(`［原文：${part.original}］`,` [Original: ${part.original}]`))):h(React.Fragment,{key:index},part.text)));
}
export default function WorkflowContent({job,workflow,seek,loadDiagnosticPoint,onKnowledgeBrowse}){
 if(!currentWorkflow(job,workflow))return h('p',{className:'notice'},b('当前任务的自动分析尚未开启，或来源正在重新核对。','Automatic analysis has not started, or the source is being checked.'));
 const full=phaseResult(job,workflow,'full');
 return h(React.Fragment,null,...(full?['full','opening']:['opening','full']).map(phase=>{
  const entry=workflow.phases[phase],result=phaseResult(job,workflow,phase),partial=phasePartial(job,workflow,phase),counts=countProgress(entry.stage?.completed_units,entry.stage?.total_units);
   if(job.input_boundary_policy==='pause-safe-v1'&&phase==='opening'&&!result&&['pending','skipped','superseded'].includes(entry.state))return h('article',{key:phase,'aria-label':phaseTitle(phase)},h('h3',null,phaseTitle(phase)),h('p',{className:'notice',role:'status'},entry.state==='superseded'?(entry.source_expired?b('已使用的开篇来源发生变化，原初判已过期。','The opening source changed. The previous opening analysis is stale.'):b('开篇结果已让位于全文分析。','Full-source analysis supersedes the opening result.')):entry.state==='skipped'?b('本次开篇初判已跳过。','Opening analysis was skipped.'):job.state==='completed'?b('转写已完成；开篇初判尚无可展示结果，请查看全文分析状态。','Transcription finished without an opening result. Check full-source analysis.'):b('等待约 1000 字可靠、闭合的开篇来源，按已确认的稳定原文触发初判。','Waiting for about 1,000 reliable characters from a complete opening passage.')));
  const failure=phaseFailure(entry),draft=phaseDraft(job,workflow,phase),protectedOutput=entry.error_code==='credential_reflection';
  const article=h('article',{key:phase,'aria-label':phaseTitle(phase)},h('h3',null,phaseTitle(phase)),
   h('p',{role:'status'},result&&phase==='opening'?b('已保存 · 仅含开篇资料','Saved · Opening only'):entry.state==='completed'&&!result?b('记录已结束，完整结果尚未核对','Finished · Full result unverified'):phaseLabel(entry.state)),
   failure&&h('div',{className:'notice',role:'alert'},h('p',null,failure.reason),h('details',null,h('summary',null,b('查看失败诊断','View failure diagnosis')),failure.detail&&h('p',null,failure.detail),h('p',null,failure.next))),
   entry.stage&&['queued','running'].includes(entry.state)&&h('p',{className:'notice'},stageLabel(entry.stage),counts?b(` · 本阶段 ${counts.completed}/${counts.total}`,` · This stage ${counts.completed}/${counts.total}`):''),
   !protectedOutput&&!result&&entry.validation_report&&h(CitationDiagnostics,{report:entry.validation_report,seek,rawDraft:draft?.text,loadPoint:loadDiagnosticPoint?((index,call)=>loadDiagnosticPoint(phase,index,call)):undefined}),
    !protectedOutput&&result?h(React.Fragment,null,h(UnderstandingView,{result,seek,scope:phase,label:phaseTitle(phase),knowledgeKey:workflowKnowledgeKey(workflow,phase)}),entry.validation_report&&h(CitationDiagnostics,{report:entry.validation_report,seek,showMatched:false,loadPoint:loadDiagnosticPoint?((index,call)=>loadDiagnosticPoint(phase,index,call)):undefined})):
    !protectedOutput&&h(React.Fragment,null,partial&&h(VerifiedPartial,{value:partial,seek,knowledgeOwner:workflowKnowledgeKey(workflow,phase)}),
   entry.state==='superseded'||entry.state==='skipped'?h('p',null,b('开篇结果已让位于全文分析。','Full-source analysis supersedes the opening result.')):draft?.text?
    !entry.validation_report&&h('details',{className:'draft'},h('summary',null,b('来源与生成详情','Source and generation details')),h('p',null,b('原始回答 · 尚未核对来源、可能仅覆盖一个分块','Raw answer · Sources unchecked, may cover one chunk')),h('pre',null,draft.text)):
    !partial&&!failure&&h('p',null,phase==='opening'&&entry.state==='pending'?b('等待足够的开篇原文。','Waiting for enough opening text.'):entry.state==='completed'?b('已结束，但当前记录缺少可展示的完整结果。','Analysis ended. This record has no complete result to display.'):b('等待分析结果。','Waiting for analysis results.'))));
   return full&&phase==='opening'&&result?h('details',{key:phase,onToggle:event=>{if(event.target===event.currentTarget)onKnowledgeBrowse?.(event.currentTarget.open?workflowKnowledgeKey(workflow,phase):null);}},h('summary',null,b('回看开篇初判（仅开篇资料）','Review opening analysis (opening only)')),article):article;
 }));
}
