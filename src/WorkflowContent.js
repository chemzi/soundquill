import React from 'react';
import AnalysisContent from './AnalysisContent.js';
import {phaseResult,phasePartial,phaseDraft,phaseNames,phaseStates,currentWorkflow} from './workflow-client.js';
import {countProgress} from './progress-view.js';
import {analysisStageLabel} from './analysis-consent.js';
import CitationButton from './CitationButton.js';
import {phaseFailure} from './workflow-failure.js';
const h=React.createElement;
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
export default function WorkflowContent({job,workflow,seek}){
 if(!currentWorkflow(job,workflow))return h('p',{className:'notice'},'当前任务的自动分析尚未开启，或来源正在重新核对。');
 const full=phaseResult(job,workflow,'full');
 return h(React.Fragment,null,...(full?['full','opening']:['opening','full']).map(phase=>{
  const entry=workflow.phases[phase],result=phaseResult(job,workflow,phase),partial=phasePartial(job,workflow,phase),counts=countProgress(entry.stage?.completed_units,entry.stage?.total_units);
  if(job.input_boundary_policy==='pause-safe-v1'&&phase==='opening'&&!result&&['pending','skipped','superseded'].includes(entry.state))return h('article',{key:phase,'aria-label':phaseNames[phase]},h('h3',null,phaseNames[phase]),h('p',{className:'notice',role:'status'},job.state==='completed'?'本实验未运行开篇初判；使用最终全文进入后续分析。':'停顿切分实验不提供开篇增量或初判；等待转写完成后直接使用最终全文。'));
  const failure=phaseFailure(entry),draft=phaseDraft(job,workflow,phase);
  const article=h('article',{key:phase,'aria-label':phaseNames[phase]},h('h3',null,phaseNames[phase]),
   h('p',{className:'notice'},phase==='opening'?'仅依据开篇完整句，资料不完整；全文分析可修正初判。':'独立分析完整原文，核对完成后显示保存结果。'),
   h('p',{role:'status'},result&&phase==='opening'?'已保存开篇初判 · 仅基于开篇资料':entry.state==='completed'&&!result?'记录已结束，完整结果尚未核对':phaseStates[entry.state]||'状态待核'),
   failure&&h('div',{className:'notice',role:'alert'},h('p',null,failure.reason),failure.detail&&h('p',null,failure.detail),h('p',null,failure.next)),
   entry.stage&&['queued','running'].includes(entry.state)&&h('p',{className:'notice'},analysisStageLabel(entry.stage),counts?` · 本阶段 ${counts.completed}/${counts.total}`:''),
   result?h(React.Fragment,null,...result.points.map((point,index)=>h('div',{key:index},h(AnalysisContent,{text:point.claim}),
    h('div',{className:'citation-list'},...(point.citations||[]).map((citation,i)=>h(CitationButton,{key:i,citation,seek}))))),
    result.uncertainty&&h('p',null,result.uncertainty)):
   h(React.Fragment,null,partial&&h(VerifiedPartial,{value:partial,seek}),
   entry.state==='superseded'||entry.state==='skipped'?h('p',null,'开篇结果已让位于全文分析。'):draft?.text?
    h('details',{className:'draft',open:true},h('summary',null,'已收到原始回答 · 尚未核对来源、可能仅覆盖一个分块'),h('pre',null,draft.text)):
    !partial&&!failure&&h('p',null,phase==='opening'&&entry.state==='pending'?'稳定原文达到1000字且有完整句边界后，由后端开启一次初判。':entry.state==='completed'?'已结束，但当前记录缺少可展示的完整结果。':'等待已保存结果。')));
  return full&&phase==='opening'&&result?h('details',{key:phase},h('summary',null,'回看开篇初判（仅开篇资料）'),article):article;
 }));
}
