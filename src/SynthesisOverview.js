import React from 'react';
import AnalysisContent from './AnalysisContent.js';
import {attributionLabel} from './knowledge-model.js';
import SourceReferenceText from './SourceReferenceText.js';
import {bilingual as b} from './i18n/index.js';
const h=React.createElement;
const attribution=value=>b(attributionLabel(value),({author_claim:'Author’s claim',source_fact:'Source statement',analysis:'Analysis'})[value]||'Attribution unknown');
export default function SynthesisOverview({point,sections,onPoint,seek,scope='full'}){
 const label=scope==='opening'?b('开头部分概括','Opening summary'):scope==='partial'?b('本部分概括','Partial summary'):scope==='unknown'?b('现有资料概括','Available source summary'):b('整体概括','Overall summary');
 const narrativeLabel=scope==='full'?b('全文总述','Full-source overview'):scope==='opening'?b('开篇总述','Opening overview'):scope==='partial'?b('本部分总述','Partial overview'):b('现有资料总述','Available source overview');
 if(point)return h('section',{className:'synthesis-overview synthesis-narrative','aria-label':narrativeLabel},
  h('div',{className:'synthesis-narrative-heading'},h('strong',null,narrativeLabel),h('small',{className:`statement-attribution ${point.attribution}`},attribution(point.attribution))),
  h('p',{className:'synthesis-paragraph'},h(SourceReferenceText,{text:point.claim})),
  h('button',{type:'button',className:'text-action synthesis-source',onClick:()=>{onPoint?.(point.id);const target=point.citations.find(source=>source.target!==null)?.target;if(target!==undefined)seek?.(target);}},b('核对总述依据','Verify overview sources')));
 if(!sections?.length)return null;
 const order=['central_idea','overall_conclusion','author_intent'];
 return h('section',{className:'synthesis-overview','aria-label':label},scope!=='full'&&h('p',{className:'synthesis-scope'},label),...order.flatMap(key=>sections.filter(section=>section.key===key)).map(section=>h('section',{key:section.key,className:`synthesis-section ${section.key}`},
  h('h4',null,section.key==='overall_conclusion'&&scope!=='full'?b('本部分判断','Partial conclusion'):b(section.title,({central_idea:'Central idea',overall_conclusion:'Overall conclusion',author_intent:'Author’s intent'})[section.key]||section.title)),
  section.points.length?section.points.map(point=>h('div',{key:point.id,className:'synthesis-statement'},
   h('div',{className:'synthesis-statement-meta'},h('small',{className:`statement-attribution ${point.attribution}`},section.key==='author_intent'&&point.attribution==='analysis'?b('分析推断','Analytical inference'):attribution(point.attribution)),
   h('button',{type:'button',className:'text-action synthesis-source',onClick:()=>{onPoint?.(point.id);const target=point.citations.find(source=>source.target!==null)?.target;if(target!==undefined)seek?.(target);}},b('核对来源','Verify source'))),
   h(AnalysisContent,{text:point.claim}))):h('p',{className:'synthesis-unknown'},b('原文未明确说明，未代作者推定。','The source does not state the author’s intent.')))));
}
