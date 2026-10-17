import React,{useEffect,useId,useMemo,useRef,useState} from 'react';
import AnalysisContent from './AnalysisContent.js';
import {buildUnderstandingModel,shortExcerpt} from './understanding-model.js';
import {attributionLabel,buildKnowledgeModel} from './knowledge-model.js';
import SynthesisOverview from './SynthesisOverview.js';
import KnowledgeMap from './KnowledgeMap.js';
import {KnowledgePortal,useKnowledgePane} from './KnowledgePane.js';
import SourceReferenceText,{useSourceLocatorLabel} from './SourceReferenceText.js';
const h=React.createElement;
const POINT_PAGE=8,SOURCE_PAGE=6;

function SourceQuote({quote}){
 if(!quote)return h('p',{className:'understanding-source-missing'},'此引用未提供引文文字。');
 if(quote.length<=220)return h('blockquote',null,h(SourceReferenceText,{text:quote}));
 return h('details',{className:'understanding-quote'},h('summary',null,h(SourceReferenceText,{text:shortExcerpt(quote,160)}),h('span',null,'展开完整引文')),h('blockquote',null,h(SourceReferenceText,{text:quote})));
}

export default function UnderstandingView({result,seek,scope='full',label,diagnostic=false,knowledgeKey}){
 const pane=useKnowledgePane(),locatorLabel=useSourceLocatorLabel();
 const model=useMemo(()=>buildUnderstandingModel(result,{scope,label}),[result,scope,label]);
 const understanding=useMemo(()=>buildKnowledgeModel(result,model.points),[result,model]);
 const [selected,setSelected]=useState(null),[pointLimit,setPointLimit]=useState(POINT_PAGE),[sourceLimit,setSourceLimit]=useState(SOURCE_PAGE);
 const detail=useRef(null),viewId=useId(),point=model.points.find(item=>item.id===selected)||model.points[0];
 useEffect(()=>{setSelected(null);setPointLimit(POINT_PAGE);setSourceLimit(SOURCE_PAGE);},[result]);
 function choose(id,reveal=true){
  setSelected(id);setSourceLimit(SOURCE_PAGE);
  if(reveal)pane?.revealReading?.();
  // A deliberate navigation action moves both the complete claim and its sources.
  if(reveal&&typeof requestAnimationFrame==='function')requestAnimationFrame(()=>{detail.current?.focus({preventScroll:true});detail.current?.scrollIntoView({block:'nearest'});});
 }
 const sourceCount=point?.citations.length||0;
 const missing=[];
 if(diagnostic)missing.push('本次仅能展示已匹配的要点；总述/知识结构未通过完整核对。');
 else{
  const sections=[!understanding.overview&&'连贯总述',!understanding.graph&&'知识结构图'].filter(Boolean);
  if(sections.length)missing.push(understanding.schema==='understanding-v2'||understanding.declared&&understanding.schema!=='understanding-v1'?`本次缺少可用的${sections.join('和')}；已核对要点仍保留。`:`这条旧记录仅保留分论点，未保存${sections.join('和')}。`);
 }
 return h('section',{className:`understanding-view${!diagnostic&&understanding.overview?' has-narrative':''}`,'data-scope':model.scope,'aria-label':model.label},
  (diagnostic||!understanding.overview)&&h('header',{className:'understanding-header'},h('div',null,h('h3',null,model.label),h('p',null,`${model.points.length} 个要点`,model.citationCount?` · ${model.citationCount} 条来源引用`:'')),h('span',{className:'understanding-scope'},model.scopeLabel)),
  missing.length>0&&h('div',{className:`understanding-availability${diagnostic?' diagnostic':''}`,role:'status'},...missing.map(text=>h('p',{key:text},text))),
  !point?h('p',{className:'understanding-empty'},'暂无可展示的已保存要点。'):h(React.Fragment,null,
   !diagnostic&&understanding.overview&&h(SynthesisOverview,{point:understanding.overview,onPoint:choose,seek,scope:model.scope}),
   !diagnostic&&h(KnowledgePortal,{ownerKey:knowledgeKey,scopeLabel:model.scopeLabel},understanding.graph&&h(KnowledgeMap,{graph:understanding.graph,onSelect:(id,_points,options)=>choose(id,options?.reveal!==false),selectedPointId:point.id,identity:knowledgeKey,scopeLabel:model.scopeLabel})),
   !diagnostic&&understanding.graph&&pane&&knowledgeKey&&pane.activeKey!==knowledgeKey&&scope==='partial'&&h('button',{type:'button',className:'text-action knowledge-partial-action',onClick:()=>pane.activate?.(knowledgeKey)},'查看本部分知识图'),
   !diagnostic&&understanding.synthesis&&h('details',{className:'legacy-synthesis'},h('summary',null,'既有三栏目组织'),h(SynthesisOverview,{sections:understanding.synthesis,onPoint:choose,seek,scope:model.scope})),
   model.points.length>1&&h('nav',{className:'understanding-index','aria-label':model.structureLabel},
    h('div',{className:'understanding-section-heading'},h('h4',null,model.structureLabel),h('small',null,model.explicitStructure?'沿用原结果标题':'按原要点顺序 · 点击查看完整观点和来源')),
    h('ol',null,...model.points.slice(0,pointLimit).map(item=>h('li',{key:item.id},h('button',{type:'button',className:'understanding-index-item','aria-current':point.id===item.id?'true':undefined,'aria-controls':`${viewId}-detail`,onClick:()=>choose(item.id)},
     h('span',{className:'understanding-index-number','aria-hidden':true},String(item.number).padStart(2,'0')),
     h('span',{className:'understanding-index-text'},h('strong',null,h(SourceReferenceText,{text:item.title})),h('span',null,h(SourceReferenceText,{text:item.excerpt}))),
     h('span',{className:'understanding-index-arrow','aria-hidden':true},'→'))))),
    model.points.length>pointLimit&&h('button',{type:'button',className:'understanding-more',onClick:()=>setPointLimit(value=>value+POINT_PAGE)},`再显示 ${Math.min(POINT_PAGE,model.points.length-pointLimit)} 个要点`,h('span',null,`还有 ${model.points.length-pointLimit} 个`))),
   h('div',{className:'understanding-body'},
    h('article',{ref:detail,id:`${viewId}-detail`,className:'understanding-point',tabIndex:-1,'aria-label':`关键观点 ${point.number}`},
     h('div',{className:'understanding-section-heading'},h('h4',null,'关键观点'),model.points.length>1&&h('small',null,`${String(point.number).padStart(2,'0')} / ${model.points.length}`)),
     point.attribution!=='unspecified'&&h('small',{className:`statement-attribution ${point.attribution}`},attributionLabel(point.attribution)),
     h(AnalysisContent,{text:point.claim})),
    h('aside',{className:'understanding-evidence','aria-label':`要点 ${point.number} 的论证与来源`},
     h('div',{className:'understanding-section-heading'},h('h4',null,'论证与来源'),sourceCount>0&&h('small',null,`${sourceCount} 条引用`)),
     sourceCount>0?h(React.Fragment,null,
      h('ol',{className:'understanding-sources'},...point.citations.slice(0,sourceLimit).map(source=>h('li',{key:source.index},
       h('figure',null,h(SourceQuote,{quote:source.quote}),h('figcaption',null,
        source.target!==null&&typeof seek==='function'?h('button',{type:'button',className:'citation understanding-citation',title:locatorLabel(source.original),onClick:()=>seek(source.target)},source.timeLabel?`${source.timeLabel} 定位原文`:`${locatorLabel(source.original)} · 定位`,h('span',{'aria-hidden':true},' ↗')):h('span',{className:'understanding-source-missing'},'暂无可定位位置'),
        h('small',null,`引用 ${source.index+1}`)))))),
      sourceCount>sourceLimit&&h('button',{type:'button',className:'understanding-more',onClick:()=>setSourceLimit(value=>value+SOURCE_PAGE)},`再显示 ${Math.min(SOURCE_PAGE,sourceCount-sourceLimit)} 条引用`,h('span',null,`还有 ${sourceCount-sourceLimit} 条`))):h('p',{className:'understanding-source-missing'},'此要点未附可定位来源。')))),
  model.uncertainty&&h('section',{className:'understanding-uncertainty','aria-label':'待核对与限制'},h('h4',null,'待核对与限制'),h(AnalysisContent,{text:model.uncertainty})),
  understanding.declared&&understanding.issues.length>0&&h('details',{className:'source-details'},h('summary',null,'结构详情'),...understanding.issues.map(issue=>h('p',{key:issue},issue))));
}
