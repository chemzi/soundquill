import React,{useRef,useState} from 'react';
import AnalysisContent from './AnalysisContent.js';
import {phaseResult,phasePartial,phaseDraft,phaseNames,phaseStates,currentWorkflow} from './workflow-client.js';
import {countProgress} from './progress-view.js';
import {analysisStageLabel} from './analysis-consent.js';
import CitationButton from './CitationButton.js';
import {phaseFailure} from './workflow-failure.js';
const h=React.createElement;
const diagnosticReasons={invalid_analysis_structure:'回答结构无效',invalid_claim:'要点文字无效',missing_citations:'缺少来源引用',citation_limit:'引用数量超过保护上限',invalid_uncertainty:'不确定性说明无效',missing_uncertainty:'资料不足但缺少说明',invalid_citation:'引用结构无效',unknown_segment:'指定来源段不存在',invalid_quote:'引文文字无效',quote_mismatch:'引文与指定来源不一致',scope_mismatch:'引用超出本次请求来源范围',merge_citation_mismatch:'引用不在允许合并的已核对范围中',source_snapshot_missing:'缺少当时的来源快照',source_digest_mismatch:'来源身份不一致',response_missing:'没有可核对的原始回答',invalid_output_json:'原始回答不是完整有效 JSON',credential_reflection:'内容受凭据保护，不能展示',diagnostic_detail_limit:'部分详情超过诊断容量限制',generation_diagnostic_limit:'部分详情超过本轮诊断容量限制',completion_unknown:'缺少回答结束证据',call_scope_unknown:'本次请求覆盖范围未知',plan_identity_unknown:'原分析计划身份未知'};
const diagnosticReason=code=>Object.hasOwn(diagnosticReasons,code)?diagnosticReasons[code]:'该项未通过核对，具体原因未知';
const indexLabel=value=>Number.isSafeInteger(value)&&value>=0?value:'未知';
function LocatorButton({citation,seek}){
 const locator=citation?.source_locator;
 if(!locator||typeof locator.segment_id!=='string'||!locator.segment_id||!seek)return null;
 return h('button',{className:'citation',onClick:()=>seek(Number.isFinite(locator.start)&&locator.start>=0?locator.start:locator.segment_id)},'定位原文 ',locator.segment_id);
}
export function CitationDiagnostics({report,seek,showMatched=true,loadPoint}){
 const [details,setDetails]=useState({}),[busy,setBusy]=useState(null),[error,setError]=useState(''),[requested,setRequested]=useState({});
 const identity=report?.identity||{},reportKey=JSON.stringify([identity.generation_id,identity.call_index,report?.response?.sha256,report?.source_binding?.digest]);
 const current=useRef(reportKey);current.current=reportKey;
 if(!report)return null;
 if(report.schema_version!==1)return h('p',{className:'notice'},'引用诊断版本不可用，不能据此认定回答完成。');
 const originals=(report.status==='unavailable'?[]:Array.isArray(report.points)?report.points:[]).filter(point=>point&&typeof point==='object');
 const expanded=report.status==='unavailable'?{}:details[reportKey]||{};
 const points=[...originals.map(point=>expanded[point.index]||point),...Object.values(expanded).filter(point=>!originals.some(item=>item.index===point.index))];
 const matched=points.filter(point=>point.status==='matched'),failed=points.filter(point=>point.status!=='matched');
 const completion=report.response?.completion,scope=report.response?.scope;
 async function readPoint(index){
  if(!loadPoint||busy!==null)return;const expected=current.current;setBusy(index);setError('');
  try{const value=await loadPoint(index,identity.call_index);if(current.current!==expected)return;
   const same=value?.schema_version===1&&['generation_id','call_index','response_sha256','source_snapshot_digest'].every(key=>identity[key]==null||value.identity?.[key]===identity[key])&&(!report.response?.sha256||value.response?.sha256===report.response.sha256)&&(!report.source_binding?.digest||value.source_binding?.digest===report.source_binding.digest);
   const point=value?.points?.find(item=>item.index===index);
   if(!same||!point)throw Error('unavailable');
   // Keep only the currently requested bounded detail, rather than accumulating every point.
   setDetails({[expected]:{[index]:point}});
  }catch{if(current.current===expected)setError('此项详细诊断暂不可用；原记录和分析状态保持。');}finally{setBusy(null);}
 }
 const omitted=Array.isArray(report.omitted_point_ranges)?report.omitted_point_ranges:[];
 return h('section',{className:'partial-results citation-diagnostics','aria-label':'指定来源引用诊断'},
  h('h4',null,report.status==='unavailable'?'引用诊断暂不可用':matched.length?'指定来源引用匹配的部分内容':'指定来源引用诊断'),
  h('p',{className:'notice'},'引用匹配只说明引文与指定来源一致，不证明观点正确，也不改变原分析状态。'),
  h('p',{role:'status'},completion==='complete'?'回答结束证据：已完整接收。':completion==='incomplete'?'回答尚未完成；以下仅为已接收内容。':'回答结束证据未知，不能认定全文已完成。',scope==='source-chunk'?' 来源范围仅为一个分块。':scope==='full'?' 核对来源为全文；这不代表生成已完成。':' 本次请求覆盖范围未知。'),
  report.details_omitted_reason&&h('p',{className:'notice'},diagnosticReason(report.details_omitted_reason),'；总计数保留，可按原索引读取单项。'),
  Number.isSafeInteger(report.counts?.points_total)&&h('p',null,`引用匹配 ${report.counts.points_matched??0}/${report.counts.points_total} 项；未通过 ${report.counts.points_failed??0} 项。`),
  ...(showMatched?matched:[]).map((point,index)=>h('div',{key:`matched-${point.index??index}`},h('small',null,`原索引 ${indexLabel(point.index,index)} · 指定来源引用匹配`),typeof point.claim==='string'&&h(AnalysisContent,{text:point.claim}),h('div',{className:'citation-list'},...(point.citations||[]).filter(citation=>citation.status==='matched').map((citation,i)=>h(LocatorButton,{key:i,citation,seek}))))),
  ...failed.map((point,index)=>h('div',{key:`failed-${point.index??index}`},h('h4',null,`未通过引用匹配 · 原索引 ${indexLabel(point.index,index)}`),typeof point.claim==='string'&&h('details',null,h('summary',null,'查看尚未验证的要点'),h(AnalysisContent,{text:point.claim})),
   point.reason&&h('p',null,diagnosticReason(point.reason)),
   ...(Array.isArray(point.issues)?point.issues:[]).map((code,i)=>h('p',{key:`point-issue-${i}`},diagnosticReason(code))),
   ...(point.citations||[]).filter(citation=>citation.status!=='matched').map((citation,i)=>h('div',{key:i},h('p',null,`引用原索引 ${indexLabel(citation.index,i)} · ${diagnosticReason(citation.reason)} · 来源段：`,typeof citation.segment_id==='string'?citation.segment_id:'未知'),h(LocatorButton,{citation,seek}),h('details',null,h('summary',null,'查看未匹配引文'),h('pre',null,typeof citation.quote==='string'?citation.quote:'（缺少有效引文）')))),
   !(point.citations||[]).length&&!point.reason&&!(Array.isArray(point.issues)&&point.issues.length)&&h('p',null,'缺少有效引用或详细诊断，不能认定通过。'))),
  ...omitted.map((range,index)=>{
   if(!Number.isSafeInteger(range.start_index)||!Number.isSafeInteger(range.end_index)||range.end_index<=range.start_index)return null;
   const key=`${reportKey}:${index}`,selected=requested[key]??range.start_index,valid=String(selected).trim()!==''&&Number.isSafeInteger(Number(selected))&&Number(selected)>=range.start_index&&Number(selected)<range.end_index;
   return h('div',{key:`omitted-${index}`},h('p',null,`省略的要点原索引范围：[${range.start_index}, ${range.end_index})`),loadPoint&&h(React.Fragment,null,h('label',null,'要读取的原索引',h('input',{type:'number',min:range.start_index,max:range.end_index-1,step:1,value:selected,onChange:event=>setRequested(previous=>({...previous,[key]:event.target.value}))})),h('button',{className:'select',disabled:busy!==null||!valid,onClick:()=>readPoint(Number(selected))},busy===Number(selected)?'正在本机读取…':'读取此项诊断（不发送）')));
  }),
  ...points.filter(point=>point.details_omitted_reason||point.omitted_citation_ranges?.length).map((point,index)=>h('div',{key:`detail-${point.index??index}`},h('p',null,`原索引 ${indexLabel(point.index,index)} 的部分引用详情未包含。`),loadPoint&&h('button',{className:'select',disabled:busy!==null,onClick:()=>readPoint(point.index)},busy===point.index?'正在本机读取…':`读取原索引 ${point.index} 的完整诊断（不发送）`))),
  ...(Array.isArray(report.issues)?report.issues:[]).map((code,index)=>h('p',{className:'notice',key:`issue-${index}`},diagnosticReason(code))),
  typeof report.uncertainty==='string'&&report.uncertainty&&h('p',{className:'notice'},report.uncertainty),error&&h('p',{role:'status'},error));
}
function VerifiedPartial({value,seek}){
 return h('section',{className:'partial-results','aria-label':'尚未完成的分析结果'},
  h('h4',null,'已保留分块结果 · 全文分析尚未完成'),
  h('p',null,`已核对 ${value.completed_source_chunks}/${value.total_source_chunks} 个来源块的引用；引用匹配不证明结论正确，请勿将它当作全文结论。`),
  ...value.verified_reports.map((report,index)=>h('div',{key:index},...report.points.map((point,i)=>h('div',{key:i},
   h(AnalysisContent,{text:point.claim}),h('div',{className:'citation-list'},...(point.citations||[]).map((citation,j)=>h(CitationButton,{key:j,citation,seek}))))),
   report.uncertainty&&h('p',null,report.uncertainty))));
}
export function CorrectionParts({segment,view}){
 const row=view?.find(item=>item.segment_id===segment.segment_id&&item.original_text===segment.text);
 if(!row||!Array.isArray(row.parts))return segment.text;
 return h(React.Fragment,null,...row.parts.map((part,index)=>part.type==='correction'?h('span',{key:index,title:part.reason},
  part.text,h('span',{className:'correction-original'},`［原文：${part.original}］`)):h(React.Fragment,{key:index},part.text)));
}
export default function WorkflowContent({job,workflow,seek,loadDiagnosticPoint}){
 if(!currentWorkflow(job,workflow))return h('p',{className:'notice'},'当前任务的自动分析尚未开启，或来源正在重新核对。');
 const full=phaseResult(job,workflow,'full');
 return h(React.Fragment,null,...(full?['full','opening']:['opening','full']).map(phase=>{
  const entry=workflow.phases[phase],result=phaseResult(job,workflow,phase),partial=phasePartial(job,workflow,phase),counts=countProgress(entry.stage?.completed_units,entry.stage?.total_units);
  if(job.input_boundary_policy==='pause-safe-v1'&&phase==='opening'&&!result&&['pending','skipped','superseded'].includes(entry.state))return h('article',{key:phase,'aria-label':phaseNames[phase]},h('h3',null,phaseNames[phase]),h('p',{className:'notice',role:'status'},job.state==='completed'?'本实验未运行开篇初判；使用最终全文进入后续分析。':'停顿切分实验不提供开篇增量或初判；等待转写完成后直接使用最终全文。'));
  const failure=phaseFailure(entry),draft=phaseDraft(job,workflow,phase);
  const article=h('article',{key:phase,'aria-label':phaseNames[phase]},h('h3',null,phaseNames[phase]),
   h('p',{className:'notice'},phase==='opening'?'仅依据开篇完整句，资料不完整；全文分析可修正初判。':'独立分析完整原文，核对完成后显示保存结果。'),
   h('p',{role:'status'},result&&phase==='opening'?'已保存开篇初判 · 仅基于开篇资料':entry.state==='completed'&&!result?'记录已结束，完整结果尚未核对':phaseStates[entry.state]||'状态待核'),
   failure&&h('div',{className:'notice',role:'alert'},h('p',null,failure.reason),failure.detail&&h('details',null,h('summary',null,'查看失败诊断'),h('p',null,failure.detail)),h('p',null,failure.next)),
   entry.stage&&['queued','running'].includes(entry.state)&&h('p',{className:'notice'},analysisStageLabel(entry.stage),counts?` · 本阶段 ${counts.completed}/${counts.total}`:''),
   entry.validation_report&&h(CitationDiagnostics,{report:entry.validation_report,seek,showMatched:!result,loadPoint:loadDiagnosticPoint?((index,call)=>loadDiagnosticPoint(phase,index,call)):undefined}),
   result?h(React.Fragment,null,...result.points.map((point,index)=>h('div',{key:index},h(AnalysisContent,{text:point.claim}),
    h('div',{className:'citation-list'},...(point.citations||[]).map((citation,i)=>h(CitationButton,{key:i,citation,seek}))))),
    result.uncertainty&&h('p',null,result.uncertainty)):
   h(React.Fragment,null,partial&&h(VerifiedPartial,{value:partial,seek}),
   entry.state==='superseded'||entry.state==='skipped'?h('p',null,'开篇结果已让位于全文分析。'):draft?.text?
    h('details',{className:'draft'},h('summary',null,'查看原始回答 · 尚未核对来源、可能仅覆盖一个分块'),h('pre',null,draft.text)):
    !partial&&!failure&&h('p',null,phase==='opening'&&entry.state==='pending'?'稳定原文达到1000字且有完整句边界后，由后端开启一次初判。':entry.state==='completed'?'已结束，但当前记录缺少可展示的完整结果。':'等待已保存结果。')));
  return full&&phase==='opening'&&result?h('details',{key:phase},h('summary',null,'回看开篇初判（仅开篇资料）'),article):article;
 }));
}
