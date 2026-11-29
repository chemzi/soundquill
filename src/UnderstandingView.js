import React,{useEffect,useLayoutEffect,useId,useMemo,useRef,useState} from 'react';
import AnalysisContent from './AnalysisContent.js';
import Icon from './Icon.js';
import {buildUnderstandingModel,shortExcerpt} from './understanding-model.js';
import {attributionLabel,buildKnowledgeModel} from './knowledge-model.js';
import SynthesisOverview from './SynthesisOverview.js';
import KnowledgeMap from './KnowledgeMap.js';
import {KnowledgePortal,useKnowledgePane} from './KnowledgePane.js';
import SourceReferenceText,{useSourceLocatorLabel} from './SourceReferenceText.js';
import {readingNavigation} from './reading-navigation.js';
import {captureReadingAnchor,restoreReadingAnchor} from './reading-anchor.js';
import {bilingual as b,t} from './i18n/index.js';
const h=React.createElement;
const POINT_PAGE=8,SOURCE_PAGE=6;

function SourceQuote({quote}){
 if(!quote)return h('p',{className:'understanding-source-missing'},b('此引用未提供引文文字。','No quotation was saved for this citation.'));
 if(quote.length<=220)return h('blockquote',null,h(SourceReferenceText,{text:quote}));
 return h('details',{className:'understanding-quote'},h('summary',null,h(SourceReferenceText,{text:shortExcerpt(quote,160)}),h('span',null,b('展开完整引文','Expand the full quotation'))),h('blockquote',null,h(SourceReferenceText,{text:quote})));
}

export default function UnderstandingView({result,seek,scope='full',label,diagnostic=false,knowledgeKey}){
 const pane=useKnowledgePane(),locatorLabel=useSourceLocatorLabel();
 const model=useMemo(()=>buildUnderstandingModel(result,{scope,label}),[result,scope,label]);
 const displayLabel=label||b(model.label,'Content overview');
 const scopeLabel=b(model.scopeLabel,({full:'Full source',opening:'Opening source',partial:'Partial content',unknown:'Scope unverified'})[model.scope]);
 const understanding=useMemo(()=>buildKnowledgeModel(result,model.points),[result,model]);
 const navigation=useMemo(()=>readingNavigation(model,understanding),[model,understanding]);
 const [depth,setDepth]=useState('overview');
 const root=useRef(null),anchors=useRef({}),pendingAnchor=useRef(null);
 const [selected,setSelected]=useState(null),[pointLimit,setPointLimit]=useState(POINT_PAGE),[sourceLimit,setSourceLimit]=useState(SOURCE_PAGE);
 const detail=useRef(null),viewId=useId(),point=model.points.find(item=>item.id===selected)||navigation[0]||model.points[0];
 useEffect(()=>{setSelected(null);setPointLimit(POINT_PAGE);setSourceLimit(SOURCE_PAGE);setDepth('overview');anchors.current={};pendingAnchor.current=null;},[knowledgeKey]);
 const readingDepth=depth==='overview'&&(diagnostic||!understanding.overview)?'points':depth;
 function changeDepth(next,id=point?.id,fresh=false){
  const from=readingDepth==='overview'?'overview':point?.id,to=next==='overview'?'overview':id;
  anchors.current[`${readingDepth}:${from}`]=captureReadingAnchor(root.current,from,from);
  pendingAnchor.current={fallback:to,anchor:!fresh&&anchors.current[`${next}:${to}`]||{key:to,fraction:0}};
  setSelected(id);setDepth(next);
 }
 useLayoutEffect(()=>{const saved=pendingAnchor.current;if(saved){restoreReadingAnchor(root.current,saved.anchor,saved.fallback);pendingAnchor.current=null;}},[depth,selected]);
 function choose(id,reveal=true){
  changeDepth('points',id,true);setSourceLimit(SOURCE_PAGE);
  if(reveal)pane?.revealReading?.();
  // A deliberate navigation action moves both the complete claim and its sources.
  if(reveal&&typeof requestAnimationFrame==='function')requestAnimationFrame(()=>{restoreReadingAnchor(root.current,{key:id,fraction:0},id);detail.current?.focus({preventScroll:true});});
 }
 const sourceCount=point?.citations.length||0;
 const missing=[];
 if(diagnostic)missing.push(b('本次仅能展示已匹配的要点；总述/知识结构未通过完整核对。','Showing points with verified citations. The overview and knowledge map have not passed complete verification.'));
 else{
  const sections=[!understanding.overview&&b('连贯总述','overview'),!understanding.graph&&b('知识结构图','knowledge map')].filter(Boolean);
  if(sections.length)missing.push(understanding.schema==='understanding-v2'||understanding.declared&&understanding.schema!=='understanding-v1'?b(`本次缺少可用的${sections.join('和')}；已核对要点仍保留。`,`The ${sections.join(' and ')} are unavailable. Verified points are kept.`):b(`这条旧记录仅保留分论点，未保存${sections.join('和')}。`,`This older record contains separate points. It has no saved ${sections.join(' or ')}.`));
 }
 return h('section',{ref:root,className:`understanding-view${!diagnostic&&understanding.overview?' has-narrative':''}`,'data-scope':model.scope,'data-depth':readingDepth,'aria-label':displayLabel},
  h('div',{className:'reading-depth',role:'group','aria-label':b('即时阅读深度','Reading depth')},...[['overview',b('总览','Overview')],['points',t('reader.layers.points.label')],['sources',b('引用原句','Source quotations')]].map(([key,text])=>h('button',{key,type:'button','aria-pressed':readingDepth===key,disabled:key==='overview'&&(diagnostic||!understanding.overview),onClick:()=>changeDepth(key)},text)),h('small',null,readingDepth==='sources'?b('当前观点的已保存引文，非完整原文','Saved quotations for this point'):b('仅切换已保存内容','Browse saved content'))),
  (diagnostic||!understanding.overview)&&h('header',{className:'understanding-header'},h('div',null,h('h3',null,displayLabel),h('p',null,b(`${model.points.length} 个要点`,`${model.points.length} points`),model.citationCount?b(` · ${model.citationCount} 条来源引用`,` · ${model.citationCount} source citations`):'')),h('span',{className:'understanding-scope'},scopeLabel)),
  missing.length>0&&h('div',{className:`understanding-availability${diagnostic?' diagnostic':''}`,role:'status'},...missing.map(text=>h('p',{key:text},text))),
  !point?h('p',{className:'understanding-empty'},b('暂无可展示的已保存要点。','No saved points to display yet.')):h(React.Fragment,null,
   !diagnostic&&understanding.overview&&readingDepth==='overview'&&h('div',{'data-reading-anchor':'overview','data-reading-point':'overview'},h(SynthesisOverview,{point:understanding.overview,onPoint:id=>changeDepth('sources',id),scope:model.scope})),
   !diagnostic&&understanding.graph&&h(KnowledgePortal,{ownerKey:knowledgeKey,scopeLabel},h(KnowledgeMap,{graph:understanding.graph,onSelect:(id,_points,options)=>choose(id,options?.reveal!==false),selectedPointId:point.id,identity:knowledgeKey,scopeLabel})),
   !diagnostic&&understanding.graph&&pane&&knowledgeKey&&pane.activeKey!==knowledgeKey&&scope==='partial'&&h('button',{type:'button',className:'text-action knowledge-partial-action',onClick:()=>pane.activate?.(knowledgeKey)},b('查看本部分知识图','Open this partial knowledge map')),
   !diagnostic&&understanding.synthesis&&h('details',{className:'legacy-synthesis'},h('summary',null,b('既有三栏目组织','Saved three-part structure')),h(SynthesisOverview,{sections:understanding.synthesis,onPoint:choose,seek,scope:model.scope})),
   (navigation.length>1||understanding.overview&&navigation.length>0)&&h('nav',{className:'understanding-index','aria-label':b('章节与要点清单','Sections and points list')},
    h('div',{className:'understanding-section-heading'},h('h4',null,understanding.graph?b('章节与要点','Sections and points'):b('要点清单','Points list')),h('small',null,b('沿用已保存标题 · 无标题时显示原句节选','Saved titles and original excerpts'))),
    h('ol',null,...navigation.slice(0,pointLimit).map(item=>h('li',{key:item.id},h('button',{type:'button',className:'understanding-index-item','aria-current':point.id===item.id?'true':undefined,'aria-controls':`${viewId}-detail`,onClick:()=>choose(item.id)},
     h('span',{className:'understanding-index-number','aria-hidden':true},String(item.number).padStart(2,'0')),
     h('span',{className:'understanding-index-text'},h('strong',null,h(SourceReferenceText,{text:item.title})),h('small',null,item.timeLabel,item.fallback?b(' · 原句节选',' · Source excerpt'):'')),
     h(Icon,{name:'jump',className:'understanding-index-arrow'}))))),
    navigation.length>pointLimit&&h('button',{type:'button',className:'understanding-more',onClick:()=>setPointLimit(value=>value+POINT_PAGE)},b(`再显示 ${Math.min(POINT_PAGE,navigation.length-pointLimit)} 个要点`,`Show ${Math.min(POINT_PAGE,navigation.length-pointLimit)} more points`),h('span',null,b(`还有 ${navigation.length-pointLimit} 个`,`${navigation.length-pointLimit} remaining`)))),
   readingDepth!=='overview'&&h('div',{className:'understanding-body'},
    h('article',{ref:detail,id:`${viewId}-detail`,className:'understanding-point','data-reading-anchor':point.id,'data-reading-point':point.id,tabIndex:-1,'aria-label':b(`关键观点 ${point.number}`,`Key point ${point.number}`)},
     h('div',{className:'understanding-section-heading'},h('h4',null,b('关键观点','Key point')),model.points.length>1&&h('small',null,`${String(point.number).padStart(2,'0')} / ${model.points.length}`)),
     point.attribution!=='unspecified'&&h('small',{className:`statement-attribution ${point.attribution}`},b(attributionLabel(point.attribution),({author_claim:'Author’s claim',source_fact:'Source statement',analysis:'Analysis'})[point.attribution]||'Attribution unknown')),
     readingDepth==='points'?h(AnalysisContent,{text:point.claim}):h('p',null,b(`要点 ${point.number} 的已保存引用 · 引用匹配不代表事实已证实`,`Saved citations for point ${point.number}. Check the facts against the source.`)),
     readingDepth==='points'&&h('button',{type:'button',className:'text-action',onClick:()=>changeDepth('sources')},b('查看引用原句','View source quotations'))),
    h('aside',{className:'understanding-evidence','aria-label':b(`要点 ${point.number} 的论证与来源`,`Evidence and sources for point ${point.number}`)},
     h('div',{className:'understanding-section-heading'},h('h4',null,b('论证与来源','Evidence and sources')),sourceCount>0&&h('small',null,b(`${sourceCount} 条引用`,`${sourceCount} citations`))),
     sourceCount>0?h(React.Fragment,null,
      h('ol',{className:'understanding-sources'},...point.citations.slice(0,sourceLimit).map(source=>h('li',{key:source.index,'data-reading-anchor':`${point.id}:citation:${source.segmentId??source.index}:${source.index}`,'data-reading-point':point.id},
       h('figure',null,h(SourceQuote,{quote:source.quote}),h('figcaption',null,
        source.target!==null&&typeof seek==='function'?h('button',{type:'button',className:'citation understanding-citation',title:locatorLabel(source.original),onClick:()=>seek(source.segmentId??source.target)},source.timeLabel?b(`${source.timeLabel} 定位原文`,`${source.timeLabel} · Jump to source`):b(`${locatorLabel(source.original)} · 定位`,`${locatorLabel(source.original)} · Jump to source`),h(Icon,{name:'jump'})):h('span',{className:'understanding-source-missing'},b('暂无可定位位置','Source position unavailable')),
        h('small',null,b(`引用 ${source.index+1}`,`Citation ${source.index+1}`))))))),
      sourceCount>sourceLimit&&h('button',{type:'button',className:'understanding-more',onClick:()=>setSourceLimit(value=>value+SOURCE_PAGE)},b(`再显示 ${Math.min(SOURCE_PAGE,sourceCount-sourceLimit)} 条引用`,`Show ${Math.min(SOURCE_PAGE,sourceCount-sourceLimit)} more citations`),h('span',null,b(`还有 ${sourceCount-sourceLimit} 条`,`${sourceCount-sourceLimit} remaining`)))):h('p',{className:'understanding-source-missing'},b('此要点未附可定位来源。','This point has no saved source position.'))))),
  model.uncertainty&&h('section',{className:'understanding-uncertainty','aria-label':b('待核对与限制','Uncertainty and limitations')},h('h4',null,b('待核对与限制','Uncertainty and limitations')),h(AnalysisContent,{text:model.uncertainty})),
  understanding.declared&&understanding.issues.length>0&&h('details',{className:'source-details'},h('summary',null,b('结构详情','Structure details')),...understanding.issues.map(issue=>h('p',{key:issue},issue))));
}
