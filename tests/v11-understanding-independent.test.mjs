// Independent contract acceptance with self-authored public synthetic statements.
// SSR and geometry assertions are not substitutes for pointer/browser acceptance.
import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {buildUnderstandingModel} from '../src/understanding-model.js';
import {buildKnowledgeModel,layoutKnowledgeGraph,fitKnowledgeTransform,zoomKnowledgeTransform} from '../src/knowledge-model.js';
import UnderstandingView from '../src/UnderstandingView.js';
import SummaryLengthControl from '../src/SummaryLengthControl.js';
import SynthesisOverview from '../src/SynthesisOverview.js';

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

test('v11 independent: wide long tree initially limits visible nodes and keeps an expansion route',()=>{
 const html=render(UnderstandingView,{result:longReport(200,true)});
 const visible=(html.match(/class="knowledge-node(?: selected)?"/g)||[]).length;
 assert.ok(visible>0&&visible<200,`initial wide tree exposed ${visible}/200 nodes`);
 assert.match(html,/展开/);
 assert.match(html,/再显示一组分支/);
 for(const wide of [false,true]){
  const graph=project(longReport(200,wide)).knowledge.graph,seen=new Set();let previous=[];
  for(let maximum=12;maximum<=204;maximum+=12){
   const layout=layoutKnowledgeGraph(graph,{maxNodes:Math.min(200,maximum)});
   const ids=layout.nodes.map(node=>node.id);
   assert.deepEqual(ids.slice(0,previous.length),previous);
   ids.forEach(id=>seen.add(id));previous=ids;
   assert.equal(layout.truncated,ids.length<200);
  }
  assert.deepEqual([...seen].sort(),graph.nodes.map(node=>node.id).sort());
 }
});

test('v11 independent: repeated zoom preserves the chosen world origin at bounded scales, including offscreen pans',()=>{
 for(const initial of [{scale:1,x:18,y:20},{scale:.3,x:-1e6,y:2e6},{scale:1.8,x:1e5,y:-1e5}]){
  const origin={x:273,y:181};let current={...initial};
  const world={x:(origin.x-current.x)/current.scale,y:(origin.y-current.y)/current.scale};
  for(const requested of [2e3,.00001,.8,1.7,.25,2,.7]){
   current=zoomKnowledgeTransform(current,requested,origin);
   assert.ok(current.scale>=.25&&current.scale<=2);
   assert.ok(Math.abs((origin.x-current.x)/current.scale-world.x)<1e-7);
   assert.ok(Math.abs((origin.y-current.y)/current.scale-world.y)<1e-7);
  }
 }
 const layout=layoutKnowledgeGraph(project(longReport()).knowledge.graph,{maxNodes:200});
 const fit=fitKnowledgeTransform(layout,{width:390,height:330});
 assert.ok(Object.values(fit).every(Number.isFinite));assert.ok(fit.scale>=.25&&fit.scale<=1);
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
