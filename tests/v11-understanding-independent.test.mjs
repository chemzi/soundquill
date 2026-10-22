// Independent contract acceptance with self-authored public synthetic statements.
// SSR and geometry assertions are not substitutes for pointer/browser acceptance.
import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import {readFileSync} from 'node:fs';
import path from 'node:path';
import {renderToStaticMarkup} from 'react-dom/server';
import {buildUnderstandingModel} from '../src/understanding-model.js';
import {buildKnowledgeModel,initialKnowledgeTopic,layoutKnowledgeGraph,fitKnowledgeTransform,zoomKnowledgeTransform} from '../src/knowledge-model.js';
import UnderstandingView from '../src/UnderstandingView.js';
import SummaryLengthControl from '../src/SummaryLengthControl.js';
import SynthesisOverview from '../src/SynthesisOverview.js';
import AnalysisContent from '../src/AnalysisContent.js';
import {SourceReferencesProvider} from '../src/SourceReferenceText.js';
import {buildSourceReferenceIndex,sourceLocatorLabel,sourceReferenceText} from '../src/source-reference-labels.js';

const render=(Component,props)=>renderToStaticMarkup(React.createElement(Component,props));
const point=(claim,attribution,index)=>({claim,attribution,citations:[{segment_id:`seg${String(index+1).padStart(6,'0')}`,quote:`公开合成原文${index}：${claim}`,start:2*index,end:2*index+1}]});
function report(){return {schema:'understanding-v1',points:[point('作者提出减少无效往返。','author_claim',0),point('全篇以有效阅读为中心。','analysis',1),point('资料提供两次观察。','source_fact',2)],uncertainty:'资料覆盖仅限本次来源。',synthesis:{central_idea:{point_indices:[1]},author_intent:{point_indices:[0]},overall_conclusion:{point_indices:[1,2]}},knowledge_graph:{nodes:[{id:'reading',parent_id:null,title:'有效阅读',point_indices:[1]},{id:'steps',parent_id:'reading',title:'往返次数',point_indices:[0]}],relations:[{source_id:'reading',target_id:'steps',relation:'related',point_indices:[0]}]}};}
function project(result){const model=buildUnderstandingModel(result);return {model,knowledge:buildKnowledgeModel(result,model.points)};}
function children(element){return React.Children.toArray(element?.props?.children).flatMap(child=>typeof child==='object'?[child,...children(child)]:[]);}

test('v11 independent: original statements, citation identities, time and uncertainty survive overview projection',()=>{
 const original=report(),before=structuredClone(original),{model,knowledge}=project(original);
 assert.deepEqual(original,before);
 for(const [index,value] of model.points.entries()){
  assert.equal(value.index,index);assert.equal(value.claim,original.points[index].claim);
  assert.equal(value.citations[0].original,original.points[index].citations[0]);
  assert.equal(value.citations[0].segmentId,original.points[index].citations[0].segment_id);
  assert.equal(value.citations[0].target,original.points[index].citations[0].start);
 }
 assert.equal(model.uncertainty,original.uncertainty);
 assert.equal(knowledge.synthesis[0].points[0],model.points[1]);
 assert.equal(knowledge.graph.nodes[0].points[0],model.points[1]);
 const html=render(UnderstandingView,{result:original,seek:()=>{}});
 assert.ok(html.indexOf('class="synthesis-overview"')<html.indexOf('class="understanding-body"'));
 for(const value of original.points)assert.ok(html.includes(value.claim));
 assert.ok(html.includes(original.points[0].citations[0].quote));
});

test('v11 independent: author intent inferred by analysis is labelled as inference; absent intent is not invented',()=>{
 const original=report();original.synthesis.author_intent.point_indices=[1];
 let html=render(UnderstandingView,{result:original});
 assert.match(html,/分析推断/);
 original.synthesis.author_intent.point_indices=[];
 html=render(UnderstandingView,{result:original});
 assert.match(html,/原文未明确说明，未代作者推定/);
 for(const attribution of ['source_fact','unspecified']){
  original.points[0].attribution=attribution;original.synthesis.author_intent.point_indices=[0];
  const section=project(original).knowledge.synthesis[1];
  const intentHtml=render(SynthesisOverview,{sections:[section]});
  assert.ok(!intentHtml.includes('作者主张'));assert.ok(!intentHtml.includes('原文主张'));
 }
});

test('v11 independent: overview source action uses the original point and reliable locator',()=>{
 const original=report();original.points[1].citations[0].source_locator={segment_id:'verified-original-id'};
 const section=project(original).knowledge.synthesis[0],selected=[],seeks=[];
 const tree=SynthesisOverview({sections:[section],onPoint:id=>selected.push(id),seek:target=>seeks.push(target)});
 const button=children(tree).find(child=>child.type==='button');button.props.onClick();
 assert.deepEqual(selected,['point-2']);assert.deepEqual(seeks,['verified-original-id']);
});

test('v11 independent: old results never acquire invented overview or knowledge relations',()=>{
 const original=report();delete original.schema;delete original.synthesis;delete original.knowledge_graph;
 const {knowledge}=project(original);assert.equal(knowledge.synthesis,null);assert.equal(knowledge.graph,null);
 const html=render(UnderstandingView,{result:original});
 assert.match(html,/仅保留分论点/);assert.ok(!html.includes('synthesis-overview'));assert.ok(!html.includes('knowledge-node'));
 assert.ok(html.includes(original.points[0].citations[0].quote));
});

test('v11 independent: saved section/code diagnostics remain readable without trusting arbitrary auxiliary prose or schema',()=>{
 for(const schema of ['understanding-v1','unknown-version',undefined]){
  const original=report();original.schema=schema;delete original.synthesis;delete original.knowledge_graph;
  original.understanding_issues=[
   {section:'synthesis',code:'invalid_point_indices',message:'UNVERIFIED-AUXILIARY-PROSE'},
   {section:'knowledge_graph',code:'graph_limit',detail:'UNVERIFIED-GRAPH-PROSE'},
   {section:'knowledge_graph',code:'graph_limit'},
   {section:'arbitrary-section',code:'invalid_structure'},
   {section:'synthesis',code:'arbitrary-code'},
   {section:'synthesis',code:'toString'},
   {section:'knowledge_graph',code:'constructor'}
  ];
  const {knowledge,model}=project(original);
  assert.equal(knowledge.declared,true);assert.equal(knowledge.synthesis,null);assert.equal(knowledge.graph,null);
  assert.equal(knowledge.issues.filter(issue=>issue.includes('invalid_point_indices')).length,1);
  assert.equal(knowledge.issues.filter(issue=>issue.includes('graph_limit')).length,1);
  const html=render(UnderstandingView,{result:original});
  assert.match(html,/整体概括：要点索引无效（invalid_point_indices）/);
  assert.match(html,/知识结构：知识结构超出容量（graph_limit）/);
  assert.match(html,/结构详情/);
  for(const forbidden of ['UNVERIFIED-AUXILIARY-PROSE','UNVERIFIED-GRAPH-PROSE','arbitrary-section','arbitrary-code','toString','constructor']){
   assert.ok(!html.includes(forbidden),`unlisted diagnostic was exposed: ${forbidden}`);
  }
  assert.equal(model.points.length,3);assert.ok(html.includes(original.points[0].citations[0].quote));
 }
});

test('v11 independent: malformed synthesis does not consume valid graph or strict-source points',()=>{
 for(const invalid of [[-1],[3],[true],[0.5],[],['0']]){
  const original=report();original.synthesis.central_idea.point_indices=invalid;
  const {model,knowledge}=project(original);assert.equal(knowledge.synthesis,null);assert.ok(knowledge.graph);
  assert.deepEqual(model.points.map(value=>value.claim),original.points.map(value=>value.claim));
  assert.match(render(UnderstandingView,{result:original}),/整体概括结构不可用/);
 }
});

test('v11 independent: invalid graph independently degrades, never replaces its assertions or regenerates',()=>{
 const mutations=[
  value=>value.nodes.push({...value.nodes[0]}),
  value=>{value.nodes[0].parent_id='steps';},
  value=>{value.nodes[1].parent_id='missing';},
  value=>{value.nodes[1].point_indices=[99];},
  value=>{value.relations[0].point_indices=[];},
  value=>{value.relations[0].target_id='missing';},
  value=>{value.relations[0].relation='invented-link';},
  value=>{value.nodes[0].title='字'.repeat(161);}
 ];
 for(const mutate of mutations){
  const original=report();mutate(original.knowledge_graph);const before=structuredClone(original);
  const {model,knowledge}=project(original);assert.equal(knowledge.graph,null);assert.ok(knowledge.synthesis);
  assert.deepEqual(original,before);assert.equal(model.points.length,3);
  const html=render(UnderstandingView,{result:original});assert.match(html,/未提供可用的知识结构/);assert.ok(html.includes(original.points[0].citations[0].quote));
 }
});

function longReport(count=200,wide=false){const original=report();original.knowledge_graph={nodes:Array.from({length:count},(_,i)=>({id:`n${i}`,parent_id:i===0?null:wide?'n0':`n${i-1}`,title:`公开主题${i}`,point_indices:[i%3]})),relations:[]};return original;}

test('v11 independent: exact graph size boundaries retain all content and reject overflow only in graph',()=>{
 const original=longReport(),{knowledge}=project(original);assert.equal(knowledge.graph.nodes.length,200);
 const full=layoutKnowledgeGraph(knowledge.graph,{maxNodes:200});assert.equal(full.nodes.length,200);
 assert.equal(new Set(full.nodes.map(node=>node.id)).size,200);
 assert.ok(full.nodes.every(node=>node.x>=0&&node.y>=0&&node.x+node.width<=full.width&&node.y+node.height<=full.height));
 const focused=layoutKnowledgeGraph(knowledge.graph,{rootId:'n150',maxNodes:200});assert.equal(focused.nodes.length,50);assert.equal(focused.nodes[0].id,'n150');
 original.knowledge_graph.nodes.push({id:'overflow',parent_id:null,title:'超限节点',point_indices:[0]});
 let projected=project(original);assert.equal(projected.knowledge.graph,null);assert.ok(projected.knowledge.synthesis);assert.equal(projected.model.points.length,3);
 const edges=report();edges.knowledge_graph.relations=Array.from({length:400},()=>({...edges.knowledge_graph.relations[0]}));assert.ok(project(edges).knowledge.graph);
 edges.knowledge_graph.relations.push({...edges.knowledge_graph.relations[0]});assert.equal(project(edges).knowledge.graph,null);
});

test('reader independent: long graphs retain all saved nodes without pagination and disclose any collapsed branches',()=>{
 const html=render(UnderstandingView,{result:longReport(200,true)});
 const visible=(html.match(/class="knowledge-node(?: selected)?"/g)||[]).length;
 assert.ok(visible>0&&visible<=200,`initial wide tree exposed ${visible}/200 nodes`);
 assert.ok(/展开|收起分支/.test(html),'all-expanded graphs still expose their branch-collapse control');
 assert.ok(!html.includes('再显示一组分支'),'saved nodes must not be hidden behind the old 12-node pagination');
 if(visible<200)assert.match(html,/折叠\s*\d+|隐藏\s*\d+/);
 for(const wide of [false,true]){
  const graph=project(longReport(200,wide)).knowledge.graph,layout=layoutKnowledgeGraph(graph);
  assert.equal(layout.nodes.length,200);
  assert.deepEqual(layout.nodes.map(node=>node.id).sort(),graph.nodes.map(node=>node.id).sort());
  const folded=layoutKnowledgeGraph(graph,{collapsed:['n0']});assert.equal(folded.nodes.length,1);
  assert.equal(graph.nodes.length,200,'collapsing changes the projection, never the saved graph');
 }
});

test('v11 independent: repeated zoom preserves the chosen world origin at bounded scales, including offscreen pans',()=>{
 for(const initial of [{scale:1,x:18,y:20},{scale:.3,x:-1e6,y:2e6},{scale:1.8,x:1e5,y:-1e5}]){
  const origin={x:273,y:181};let current={...initial};
  const world={x:(origin.x-current.x)/current.scale,y:(origin.y-current.y)/current.scale};
  for(const requested of [2e3,.00001,.8,1.7,.25,2,.7]){
   current=zoomKnowledgeTransform(current,requested,origin);
   assert.ok(current.scale>0&&current.scale<=2);
   assert.ok(Math.abs((origin.x-current.x)/current.scale-world.x)<1e-7);
   assert.ok(Math.abs((origin.y-current.y)/current.scale-world.y)<1e-7);
  }
 }
 const layout=layoutKnowledgeGraph(project(longReport()).knowledge.graph,{maxNodes:200});
 const fit=fitKnowledgeTransform(layout,{width:390,height:330});
 assert.ok(Object.values(fit).every(Number.isFinite));assert.ok(fit.scale>0&&fit.scale<=1);
});

test('v11 independent: all three slider states render their current value and next-generation promise with no fetch',()=>{
 const originalFetch=globalThis.fetch;let requests=0;
 globalThis.fetch=()=>{requests++;throw new Error('SSR must not call a provider');};
 try{
  for(const [value,label,index] of [['short','短',0],['medium','中',1],['long','长',2]]){
   const html=render(SummaryLengthControl,{value});assert.match(html,new RegExp(`aria-valuetext="${label}"`));assert.match(html,new RegExp(`value="${index}"`));assert.match(html,/用于下次生成，已有回答不变/);
  }
  assert.equal(requests,0);
 }finally{globalThis.fetch=originalFetch;}
 // Actual slider input and exactly-once submit are browser/client integration gates.
});

const V112_PARAGRAPH='本资料讨论让记录服务于理解：作者主张保留依据并区分事实与推测，以便回到原文核对结论；其进一步意图未明示，因此整体只能视为一套带限制的核对思路，不能据此断言效果。';
function v112Report(){
 const result=report();result.schema='understanding-v2';delete result.synthesis;
 result.points[1].claim=V112_PARAGRAPH;result.overview={point_index:1};
 result.knowledge_graph.nodes.push({id:'limits',parent_id:null,title:'资料限制',point_indices:[2]});
 result.knowledge_graph.relations.push({source_id:'reading',target_id:'limits',relation:'contrasts',point_indices:[2]});
 return result;
}
function assertV112Reading(result){
 const html=render(UnderstandingView,{result}),paragraph=result.points[result.overview.point_index].claim;
 const first=html.indexOf(paragraph),graph=html.indexOf('class="knowledge-map"'),body=html.indexOf('class="understanding-index"');
 assert.ok(first>=0&&graph>first&&body>graph,'one coherent overview precedes the optional graph and compact navigation');
 const paragraphPattern=new RegExp('<p(?:\\s[^>]*)?>'+paragraph.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')+'</p>');
 assert.match(html.slice(0,graph),paragraphPattern,'the overview must be natural paragraph prose, not headings or concatenated point excerpts');
 assert.ok(!html.slice(0,graph).includes('synthesis-section'),'three v1 cards must not stand in for the overview');
 assert.match(html, /核对总述依据/); // citations open in the source layer, not duplicated in the overview
 return html;
}

test('v112 independent: a dedicated sourced paragraph comes before actual nodes and every small-graph root is initially accessible',()=>{
 const result=v112Report(),before=structuredClone(result),html=assertV112Reading(result);
 assert.equal((html.match(/class="knowledge-node(?: selected)?"/g)||[]).length,result.knowledge_graph.nodes.length);
 assert.equal(project(result).knowledge.graph.relations.length,result.knowledge_graph.relations.length);
 assert.ok(!html.includes('class="knowledge-relation"'),'saved semantic relations remain data without the retired dotted network');
 for(const node of result.knowledge_graph.nodes)assert.ok(html.includes(node.title));
 assert.deepEqual(result,before);
});

test('v112 independent: missing new structures and old records disclose their limits above the points without inventing overview',()=>{
 for(const schema of ['understanding-v2','understanding-v1',undefined]){
  const result=v112Report();result.schema=schema;delete result.overview;delete result.knowledge_graph;
  result.understanding_issues=[{section:'overview',code:'missing_structure'},{section:'knowledge_graph',code:'missing_structure'}];
  const before=structuredClone(result),html=render(UnderstandingView,{result}),top=html.slice(0,html.indexOf('class="understanding-body"'));
  assert.match(top,/总述|概括/);assert.match(top,/知识图|知识结构/);
  assert.match(top,/部分|未提供|缺少|未保存|不可用|未通过|仅.*要点/);
  assert.equal(project(result).knowledge.overview,null);
  assert.ok(!html.includes('synthesis-paragraph'),'missing overview must not be reconstructed from a point');
  assert.ok(!top.includes('重新生成'),'missing structure must not uniformly instruct an automatic or inevitable resubmission');
  assert.ok(html.includes(result.points[0].citations[0].quote));assert.deepEqual(result,before);
 }
});

test('v112 independent: malformed overview index and self-link only disable their auxiliary section',()=>{
 for(const index of [true,-1,100,'1',[1]]){
  const result=v112Report();result.overview.point_index=index;
  const html=render(UnderstandingView,{result});
  assert.ok(html.includes('class="knowledge-map"'));assert.ok(html.includes(result.points[0].citations[0].quote));
  assert.ok(!html.slice(0,html.indexOf('class="knowledge-map"')).includes(V112_PARAGRAPH));
 }
 const result=v112Report();result.knowledge_graph.relations[0].target_id=result.knowledge_graph.relations[0].source_id;
 const html=render(UnderstandingView,{result});assert.ok(!html.includes('class="knowledge-map"'));assert.match(html,/<p class="synthesis-paragraph">/);assert.ok(html.includes(V112_PARAGRAPH));
});

test('v112 independent: matched failure points do not acquire full overview or graph even if auxiliary fields survive locally',()=>{
 const html=render(UnderstandingView,{result:v112Report(),scope:'unknown',diagnostic:true});
 assert.match(html,/本次仅能展示已匹配的要点；总述\/知识结构未通过完整核对/);
 assert.ok(!html.includes('synthesis-paragraph'));assert.ok(!html.includes('class="knowledge-map"'));
 assert.ok(!html.includes('重新生成'));assert.ok(!html.includes('模型未返回'));
});

test('v112 independent: production GET records from saved SSE retain the same overview, graph and missing-state behavior',
 {skip:!process.env.SOUNDQUILL_CONTROLLED_REPLAY_DIR},()=>{
  const directory=path.resolve(process.env.SOUNDQUILL_CONTROLLED_REPLAY_DIR);
  const load=scenario=>JSON.parse(readFileSync(path.join(directory,scenario,'get-document.json'),'utf8'));
  const normal=load('normal');assert.equal(normal.state,'completed');assert.equal(normal.pipeline_version,6);
  assertV112Reading(normal.result);
  const missing=load('missing_fields');assert.equal(missing.state,'completed');assert.equal(missing.pipeline_version,6);
  const html=render(UnderstandingView,{result:missing.result}),top=html.slice(0,html.indexOf('class="understanding-body"'));
  assert.match(top,/总述|概括/);assert.match(top,/知识图|知识结构/);assert.ok(!top.includes('重新生成'));
  for(const scenario of ['truncated','bad_reference']){
   const failed=load(scenario);assert.equal(failed.state,'failed');assert.equal(failed.result,null);
   assert.ok(failed.partial_result?.draft?.text,'actual saved rejected/truncated draft remains available to failure UI');
  }
 });

test('reader independent: default fit contains the complete expanded geometry with padding, including 200-node deep and wide graphs',()=>{
 for(const wide of [false,true]){
  const graph=project(longReport(200,wide)).knowledge.graph,layout=layoutKnowledgeGraph(graph);
  assert.equal(layout.nodes.length,200);
  for(const viewport of [{width:340,height:220},{width:380,height:420},{width:620,height:600}]){
   const fit=fitKnowledgeTransform(layout,viewport);
   assert.ok(fit.scale>0&&Number.isFinite(fit.scale));
   assert.ok(fit.x>=19.9&&fit.y>=19.9,'fit must leave at least 20px around the graph');
   assert.ok(fit.x+layout.width*fit.scale<=viewport.width-19.9);
   assert.ok(fit.y+layout.height*fit.scale<=viewport.height-19.9);
   for(const node of layout.nodes){
    assert.ok(node.x*fit.scale+fit.x>=0&&node.y*fit.scale+fit.y>=0);
    assert.ok((node.x+node.width)*fit.scale+fit.x<=viewport.width);
    assert.ok((node.y+node.height)*fit.scale+fit.y<=viewport.height);
   }
  }
 }
 const forest=longReport(200,true);forest.knowledge_graph.nodes.forEach(node=>{node.parent_id=null;node.title='公开的长主题标题'.repeat(12);});
 const graph=project(forest).knowledge.graph;
 assert.equal(initialKnowledgeTopic(graph),'','default complete structure must not silently omit other root topics');
 assert.equal(layoutKnowledgeGraph(graph).nodes.length,200);
});

test('reader independent: source labels are understandable while explicit locators and original seek identity stay authoritative',()=>{
 const original=report();original.points=[point('公开合成来源定位。','source_fact',0)];
 const citation=original.points[0].citations[0];citation.segment_id='seg999999';citation.start=999;
 citation.source_locator={segment_id:'seg000022',start:null};
 const model=buildUnderstandingModel(original),source=model.points[0].citations[0];
 assert.equal(source.original,citation);assert.equal(source.segmentId,'seg000022');assert.equal(source.target,'seg000022');
 assert.equal(source.timeLabel,null,'an untimed explicit locator cannot borrow the model timestamp');
 const segments=[{segment_id:'seg000900',start:null},{segment_id:'seg000001',start:null},{segment_id:'seg000022',start:42}];
 const beforeSegments=structuredClone(segments),index=buildSourceReferenceIndex(segments);
 const renderSources=props=>renderToStaticMarkup(React.createElement(SourceReferencesProvider,{segments},React.createElement(UnderstandingView,props)));
 assert.equal(sourceLocatorLabel(citation,index),'原文第3段','actual source order, not the digits in its internal ID, defines the ordinal');
 assert.equal(sourceLocatorLabel(citation),'原文片段22（来源待核）');
 assert.equal(sourceReferenceText('seg000022',index),'0:42 原文');
 let html=renderSources({result:original,seek(){}});
 const visibleText=markup=>markup.replace(/<[^>]*>/g,'');
 assert.match(html,/原文第\s*3\s*段/);assert.ok(!html.includes('16:39'));assert.ok(!html.includes('0:42'));assert.ok(!visibleText(html).includes('seg000022'));
 citation.source_locator={segment_id:'seg000022',start:7.25};
 html=renderSources({result:original,seek(){}});assert.match(html,/0:07/);assert.ok(!visibleText(html).includes('seg000022'));
 const after=buildUnderstandingModel(original).points[0].citations[0];assert.equal(after.target,7.25);assert.equal(after.original,citation);
 citation.source_locator={segment_id:'<script>not-an-ordinal</script>',start:null};
 html=renderSources({result:original,seek(){}});assert.ok(!html.includes('<script>'));assert.ok(!/原文第\s*\d+\s*段/.test(html));
 assert.equal(buildUnderstandingModel(original).points[0].citations[0].target,'<script>not-an-ordinal</script>');
 assert.deepEqual(segments,beforeSegments);
 const raw='# seg000022\n\n来自seg000022的说明。\n\n```json\n{"segment_id":"seg000022"}\n```',unchanged=raw;
 const content=renderToStaticMarkup(React.createElement(SourceReferencesProvider,{segments},React.createElement(AnalysisContent,{text:raw})));
 assert.match(content,/0:42 原文/);assert.match(content,/<pre><code>.*seg000022.*<\/code><\/pre>/s);assert.equal(raw,unchanged);
});
