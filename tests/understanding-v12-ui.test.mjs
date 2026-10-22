// Public synthetic UI projections; the frozen provider/storage replay is a separate gate.
import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {buildUnderstandingModel} from '../src/understanding-model.js';
import {buildKnowledgeModel,initialKnowledgeTopic,layoutKnowledgeGraph} from '../src/knowledge-model.js';
import UnderstandingView from '../src/UnderstandingView.js';
import SynthesisOverview from '../src/SynthesisOverview.js';
import KnowledgeMap from '../src/KnowledgeMap.js';
import WorkflowContent,{CitationDiagnostics} from '../src/WorkflowContent.js';
import {SourceReferencesProvider} from '../src/SourceReferenceText.js';

const render=(Component,props)=>renderToStaticMarkup(React.createElement(Component,props));
const narrative='这份资料围绕怎样把记录转化为可靠理解展开，作者希望读者回到原始依据，而不是直接接受整理后的判断。论证先要求保留来源，再区分事实与推断，最后强调不确定性应当明确保留；因此，结论是让每项判断都可核对，而非把摘要当作事实认证。';
const point=(claim,index=0)=>({claim,attribution:index===0?'analysis':'author_claim',citations:[{segment_id:`s${index}`,start:index,end:index+1,quote:`公开合成来源${index}`} ]});
function result(){return {schema:'understanding-v2',overview:{point_index:0},points:[point(narrative),point('每项判断都应回到原始依据。',1)],uncertainty:'公开合成资料。',knowledge_graph:{nodes:[{id:'understand',parent_id:null,title:'可靠理解',point_indices:[0]},{id:'evidence',parent_id:null,title:'原始依据',point_indices:[1]}],relations:[{source_id:'evidence',target_id:'understand',relation:'supports',point_indices:[1]}]}};}
const project=value=>buildKnowledgeModel(value,buildUnderstandingModel(value).points);
const descendants=value=>React.Children.toArray(value?.props?.children).flatMap(child=>typeof child==='object'?[child,...descendants(child)]:[]);

test('v12 saved overview is a single original paragraph before the actual graph and every point navigation',()=>{
 const value=result(),before=structuredClone(value),model=buildUnderstandingModel(value),knowledge=project(value);
 assert.equal(knowledge.overview.claim,narrative);assert.equal(knowledge.overview.id,'point-1');assert.equal(knowledge.synthesis,null);
 assert.equal(knowledge.overview.citations[0].original,value.points[0].citations[0]);
 const html=render(UnderstandingView,{result:value,seek(){}}),paragraph=html.indexOf('class="synthesis-paragraph"'),graph=html.indexOf('class="knowledge-map"'),navigation=html.indexOf('class="understanding-index"');
 assert.ok(paragraph>=0&&paragraph<graph&&graph<navigation);assert.match(html,/<p class="synthesis-paragraph">[^<]+<\/p>/);
 assert.ok(!html.includes('class="understanding-header"'));assert.match(html,/aria-label="全文总述"/);
 assert.equal((html.match(/class="synthesis-paragraph"/g)||[]).length,1);assert.ok(!html.includes('class="synthesis-section '));
 assert.equal((html.match(/class="knowledge-node(?: selected)?"/g)||[]).length,2);assert.equal((html.match(/class="knowledge-relation"/g)||[]).length,0);assert.equal(knowledge.graph.relations.length,1);
 assert.equal((html.match(/class="understanding-index-item"/g)||[]).length,model.points.length-1);assert.ok(!html.includes('重新生成'));
 assert.deepEqual(value,before);
});

test('v12 overview rejects malformed indices and nonparagraph text while retaining the graph and points',()=>{
 for(const index of [true,false,-1,2,0.5,'0',null,undefined]){
  const value=result();value.overview.point_index=index;const knowledge=project(value);
  assert.equal(knowledge.overview,null);assert.ok(knowledge.graph);assert.equal(buildUnderstandingModel(value).points.length,2);
  const html=render(UnderstandingView,{result:value});assert.match(html,/本次缺少可用的连贯总述/);assert.ok(!html.includes('class="synthesis-paragraph"'));
 }
 for(const claim of ['# 标题','#','- 第一项','-','1. 第一项','1.','第一段\n\n第二段','标题\n正文','第一段\u2028第二段','第一段\u2029第二段','```text```','> 引用','| 表格']){
  const value=result();value.points[0].claim=claim;assert.equal(project(value).overview,null,claim);assert.ok(project(value).graph);
 }
 const value=result();value.points[0].citations=[];assert.equal(project(value).overview,null);
});

test('v12 missing and invalid sections are visible before point reading without a promised regeneration',()=>{
 for(const mutate of [value=>{delete value.overview;delete value.knowledge_graph;},value=>{value.overview.point_index=99;value.knowledge_graph.relations[0].target_id='evidence';}]){
  const value=result();mutate(value);const html=render(UnderstandingView,{result:value});
  assert.match(html,/本次缺少可用的连贯总述和知识结构图/);
  assert.ok(html.indexOf('class="understanding-availability"')<html.indexOf('class="understanding-index"'));
  assert.ok(!html.includes('重新生成'));assert.ok(html.includes(narrative));
 }
 const value=result();delete value.schema;delete value.overview;delete value.knowledge_graph;
 value.understanding_issues=[{section:'overview',code:'missing_schema'},{section:'knowledge_graph',code:'empty_graph'},{section:'overview',code:'invalid_overview',text:'UNVERIFIED-RAW-TEXT'},{section:'overview',code:'constructor'}];
 const html=render(UnderstandingView,{result:value});assert.match(html,/连贯总述：缺少结构版本/);assert.match(html,/知识结构：知识结构没有节点/);assert.match(html,/连贯总述：总述不是完整单段文字/);
 assert.ok(!html.includes('UNVERIFIED-RAW-TEXT'));assert.ok(!html.includes('constructor'));
});

test('v1 three-column organization stays folded and is never promoted to a saved narrative',()=>{
 const value=result();value.schema='understanding-v1';delete value.overview;
 value.synthesis={central_idea:{point_indices:[0]},author_intent:{point_indices:[]},overall_conclusion:{point_indices:[1]}};
 const html=render(UnderstandingView,{result:value});assert.match(html,/旧记录仅保留分论点，未保存连贯总述/);
 assert.match(html,/<details class="legacy-synthesis"><summary>既有三栏目组织/);assert.ok(!html.includes('<details class="legacy-synthesis" open'));
 assert.ok(!html.includes('class="synthesis-paragraph"'));assert.ok(html.includes('class="knowledge-map"'));
 delete value.knowledge_graph;assert.match(render(UnderstandingView,{result:value}),/旧记录仅保留分论点，未保存连贯总述和知识结构图/);
});

test('diagnostic reading explicitly withholds unverified overview and graph without blaming model output',()=>{
 const value=result(),report={...value,schema_version:1,status:'partial',response:{completion:'complete',scope:'full'},points:value.points.map((p,index)=>({...p,index,status:'matched',citations:p.citations.map(c=>({...c,status:'matched',source_locator:{segment_id:c.segment_id,start:c.start}}))}))};
 const html=render(CitationDiagnostics,{report,seek(){}});
 assert.match(html,/本次仅能展示已匹配的要点；总述\/知识结构未通过完整核对/);
 assert.ok(!html.includes('旧记录'));assert.ok(!html.includes('重新生成'));assert.ok(!html.includes('模型未返回'));
 assert.ok(!html.includes('class="synthesis-paragraph"'));assert.ok(!html.includes('class="knowledge-map"'));assert.ok(!html.includes('全文资料'));
 assert.ok(html.includes(value.points[0].citations[0].quote));assert.match(html,/指定来源引用匹配/);
});

test('small multiple-root graphs initially show both nodes and their relation with visible counts',()=>{
 const graph=project(result()).graph,topic=initialKnowledgeTopic(graph),layout=layoutKnowledgeGraph(graph,{rootId:topic});
 assert.equal(topic,'');assert.equal(layout.nodes.length,2);assert.equal(layout.relations.length,1);
 const html=render(KnowledgeMap,{graph});assert.match(html,/已显示 2 \/ 总计 2 · 折叠 0/);assert.match(html,/<option value="" selected="">全部主题/);assert.match(html,/阅读大小（100%）/);
 const wide={...graph,nodes:Array.from({length:13},(_,index)=>({...graph.nodes[0],id:`root${index}`}))};assert.equal(initialKnowledgeTopic(wide),'');
 const noLinks=render(KnowledgeMap,{graph:{...graph,relations:[]}});assert.equal((noLinks.match(/class="knowledge-relation"/g)||[]).length,0);
});

test('single-paragraph source action selects the original point and its verified locator',()=>{
 const value=result();value.points[0].citations[0].source_locator={segment_id:'verified-source'};
 const selected=[],seeks=[],tree=SynthesisOverview({point:project(value).overview,onPoint:id=>selected.push(id),seek:target=>seeks.push(target)});
 descendants(tree).find(node=>node.type==='button').props.onClick();assert.deepEqual(selected,['point-1']);assert.deepEqual(seeks,['verified-source']);
 for(const scope of ['opening','partial','unknown']){const html=render(UnderstandingView,{result:value,scope});assert.ok(!html.includes('全文资料'));assert.ok(!html.includes('已完成'));}
});

test('pause-safe opening text reflects pending, skipped and expired states without disabling the real preview',()=>{
 const job={id:'synthetic',state:'running',asr_attempt_id:'attempt',input_boundary_policy:'pause-safe-v1'};
 const workflow={armed:true,job_id:job.id,attempt_id:job.asr_attempt_id,state:'armed',phases:{opening:{state:'pending'},full:{state:'pending'}}};
 let html=render(WorkflowContent,{job,workflow});assert.match(html,/等待约 1000 字可靠、闭合的开篇来源/);assert.ok(!html.includes('不提供开篇'));
 workflow.phases.opening.state='skipped';html=render(WorkflowContent,{job,workflow});assert.match(html,/本次开篇初判已跳过/);assert.ok(!html.includes('已使用最终全文'));
 workflow.phases.opening={state:'superseded',source_expired:true};html=render(WorkflowContent,{job,workflow});assert.match(html,/原初判已过期/);
});

test('UnderstandingView preserves fenced code bytes while ordinary text and untimed visible source actions use ordinal labels',()=>{
 const value=result(),segments=Array.from({length:22},(_,index)=>({segment_id:`seg${String(index+1).padStart(6,'0')}`,start:index===21?null:index}));
 value.points[0].claim='正文引用 seg000022。\n\n```json\n{"segment_id":"seg000022"}\n```';
 value.points[0].citations=[{segment_id:'seg000022',start:999,quote:'原文 seg000022。',source_locator:{segment_id:'seg000022'}}];
 value.uncertainty='待核对 seg000022。\n\n```json\n{"source":"seg000022"}\n```';
 const before=structuredClone(value),html=renderToStaticMarkup(React.createElement(SourceReferencesProvider,{segments},React.createElement(UnderstandingView,{result:value,seek(){}})));
 const codes=[...html.matchAll(/<pre><code>([\s\S]*?)<\/code><\/pre>/g)].map(match=>match[1]);
 assert.deepEqual(codes,['{&quot;segment_id&quot;:&quot;seg000022&quot;}','{&quot;source&quot;:&quot;seg000022&quot;}']);
 assert.match(html,/<p>正文引用 原文第22段。<\/p>/);assert.match(html,/<p>待核对 原文第22段。<\/p>/);
 assert.match(html,/<button[^>]*class="citation understanding-citation"[^>]*>原文第22段 · 定位/);
 assert.ok(!html.includes('16:39 定位原文'));assert.deepEqual(value,before);
});
