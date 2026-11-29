import React from 'react';
import {markdownBlocks,inlineNodes} from './analysis-markdown.js';
import SourceReferenceText from './SourceReferenceText.js';
import {bilingual as b} from './i18n/index.js';
import {useLocale} from './i18n/react.js';
const h=React.createElement;
function inline(text){return inlineNodes(text).map((node,index)=>node.type==='text'?h(SourceReferenceText,{key:index,text:node.text}):node.type==='link'?h('a',{key:index,href:node.href,target:'_blank',rel:'noopener noreferrer'},h(SourceReferenceText,{text:node.text})):h(node.type==='strong'?'strong':node.type==='em'?'em':'code',{key:index},h(SourceReferenceText,{text:node.text})));}
function AnalysisContent({text}){
 useLocale();
 return h('div',{className:'analysis-content'},markdownBlocks(text).map((block,index)=>{
  if(block.type==='heading')return h('h'+block.level,{key:index},inline(block.text));
  if(block.type==='list')return h(block.ordered?'ol':'ul',{key:index,...(block.ordered?{start:block.start}:{})},block.items.map((item,j)=>h('li',{key:j},inline(item))));
  if(block.type==='code')return h('pre',{key:index},h('code',null,block.text));
  if(block.type==='table')return h('div',{key:index,className:'analysis-table-scroll',tabIndex:0,role:'region','aria-label':b('分析表格，可横向滚动','Analysis table, scroll horizontally')},h('table',null,
   h('thead',null,h('tr',null,block.header.map((cell,j)=>h('th',{key:j,scope:'col',style:{textAlign:block.align[j]}},inline(cell))))),
   h('tbody',null,block.rows.map((row,j)=>h('tr',{key:j},row.map((cell,k)=>h('td',{key:k,style:{textAlign:block.align[k]}},inline(cell))))))));
  return h('p',{key:index},inline(block.text));
 }));
}
export default React.memo(AnalysisContent);
