import React from 'react';
import AnalysisContent from './AnalysisContent.js';
import {attributionLabel} from './knowledge-model.js';
import SourceReferenceText from './SourceReferenceText.js';
const h=React.createElement;
export default function SynthesisOverview({point,sections,onPoint,seek,scope='full'}){
 const label=scope==='opening'?'开头部分概括':scope==='partial'?'本部分概括':scope==='unknown'?'现有资料概括':'整体概括';
 const narrativeLabel=scope==='full'?'全文总述':scope==='opening'?'开篇总述':scope==='partial'?'本部分总述':'现有资料总述';
 if(point)return h('section',{className:'synthesis-overview synthesis-narrative','aria-label':narrativeLabel},
  h('div',{className:'synthesis-narrative-heading'},h('strong',null,narrativeLabel),h('small',{className:`statement-attribution ${point.attribution}`},attributionLabel(point.attribution))),
  h('p',{className:'synthesis-paragraph'},h(SourceReferenceText,{text:point.claim})),
  h('button',{type:'button',className:'text-action synthesis-source',onClick:()=>{onPoint?.(point.id);const target=point.citations.find(source=>source.target!==null)?.target;if(target!==undefined)seek?.(target);}},'核对总述依据'));
 if(!sections?.length)return null;
 const order=['central_idea','overall_conclusion','author_intent'];
 return h('section',{className:'synthesis-overview','aria-label':label},scope!=='full'&&h('p',{className:'synthesis-scope'},label),...order.flatMap(key=>sections.filter(section=>section.key===key)).map(section=>h('section',{key:section.key,className:`synthesis-section ${section.key}`},
  h('h4',null,section.key==='overall_conclusion'&&scope!=='full'?'本部分判断':section.title),
  section.points.length?section.points.map(point=>h('div',{key:point.id,className:'synthesis-statement'},
   h('div',{className:'synthesis-statement-meta'},h('small',{className:`statement-attribution ${point.attribution}`},section.key==='author_intent'&&point.attribution==='analysis'?'分析推断':attributionLabel(point.attribution)),
   h('button',{type:'button',className:'text-action synthesis-source',onClick:()=>{onPoint?.(point.id);const target=point.citations.find(source=>source.target!==null)?.target;if(target!==undefined)seek?.(target);}},'核对来源')),
   h(AnalysisContent,{text:point.claim}))):h('p',{className:'synthesis-unknown'},'原文未明确说明，未代作者推定。'))));
}
