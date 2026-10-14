import React from 'react';
import AnalysisContent from './AnalysisContent.js';
import {phaseResult,phaseNames,phaseStates,currentWorkflow} from './workflow-client.js';
import {countProgress} from './progress-view.js';
import {analysisStageLabel} from './analysis-consent.js';
import CitationButton from './CitationButton.js';
const h=React.createElement;
export function CorrectionParts({segment,view}){
 const row=view?.find(item=>item.segment_id===segment.segment_id&&item.original_text===segment.text);
 if(!row||!Array.isArray(row.parts))return segment.text;
 return h(React.Fragment,null,...row.parts.map((part,index)=>part.type==='correction'?h('span',{key:index,title:part.reason},
  part.text,h('span',{className:'correction-original'},`［原文：${part.original}］`)):h(React.Fragment,{key:index},part.text)));
}
export default function WorkflowContent({job,workflow,seek}){
 if(!currentWorkflow(job,workflow))return h('p',{className:'notice'},'当前任务的自动分析尚未开启，或来源正在重新核对。');
 return h(React.Fragment,null,...['opening','full'].map(phase=>{
  const entry=workflow.phases[phase],result=phaseResult(job,workflow,phase),counts=countProgress(entry.stage?.completed_units,entry.stage?.total_units);
  return h('article',{key:phase,'aria-label':phaseNames[phase]},h('h3',null,phaseNames[phase]),
   h('p',{className:'notice'},phase==='opening'?'仅依据开篇完整句，资料不完整；全文分析可修正初判。':'独立分析完整原文，核对完成后显示保存结果。'),
   h('p',{role:'status'},phaseStates[entry.state]||'状态待核'),
   entry.stage&&['queued','running'].includes(entry.state)&&h('p',{className:'notice'},analysisStageLabel(entry.stage),counts?` · 本阶段 ${counts.completed}/${counts.total}`:''),
   result?h(React.Fragment,null,...result.points.map((point,index)=>h('div',{key:index},h(AnalysisContent,{text:point.claim}),
    h('div',{className:'citation-list'},...(point.citations||[]).map((citation,i)=>h(CitationButton,{key:i,citation,seek}))))),
    result.uncertainty&&h('p',null,result.uncertainty)):
   entry.state==='superseded'||entry.state==='skipped'?h('p',null,'开篇结果已让位于全文分析。'):entry.draft?.text&&['queued','running'].includes(entry.state)?
    h('details',{className:'draft'},h('summary',null,'已收到模型草稿 · 尚未核对来源'),h('pre',null,entry.draft.text)):
    h('p',null,phase==='opening'&&entry.state==='pending'?'稳定原文达到1000字且有完整句边界后，由后端开启一次初判。':'等待已保存结果。'));
 }));
}
