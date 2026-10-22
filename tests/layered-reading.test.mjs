import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import AnalysisContent from '../src/AnalysisContent.js';
import {buildUnderstandingModel,shortExcerpt} from '../src/understanding-model.js';
import {attributionLabel,buildKnowledgeModel} from '../src/knowledge-model.js';
import {readingNavigation} from '../src/reading-navigation.js';
import SynthesisOverview from '../src/SynthesisOverview.js';
import KnowledgeMap from '../src/KnowledgeMap.js';
import {KnowledgePortal} from '../src/KnowledgePane.js';
import SourceReferenceText from '../src/SourceReferenceText.js';
import {analysisReadingStatus} from '../src/analysis-reader-state.js';

const value={schema:'understanding-v2',overview:{point_index:0},points:[
 {claim:'合成总述只出现一次。',citations:[{segment_id:'s1',quote:'保留来源。',start:0,end:5}]},
 {claim:'第二个观点的完整陈述。',citations:[{segment_id:'s2',quote:'核对依据。',start:5,end:10}]},
 {claim:'第三个观点的完整陈述。',citations:[{segment_id:'s3',quote:'保留不确定性。',source_locator:{segment_id:'s3'},start:999,end:1000}]}],
 knowledge_graph:{nodes:[{id:'root',parent_id:null,title:'阅读方法',point_indices:[0]},{id:'detail',parent_id:'root',title:'核对依据',point_indices:[1]}],relations:[]},uncertainty:'公开合成回归。'};

function harness(result){
 const slots=[],effects=[];let cursor=0;
 const useState=initial=>{const at=cursor++;if(!(at in slots))slots[at]=initial;return [slots[at],value=>{slots[at]=typeof value==='function'?value(slots[at]):value;}];};
 const useRef=initial=>{const at=cursor++;return slots[at]??={current:initial};};
 const useLayoutEffect=effect=>effects.push(effect);
 const dependencies={React,useState,useRef,useId:()=> 'reader-test',useMemo:fn=>fn(),useEffect:()=>{},useLayoutEffect,AnalysisContent,buildUnderstandingModel,shortExcerpt,attributionLabel,buildKnowledgeModel,readingNavigation,SynthesisOverview,KnowledgeMap,KnowledgePortal,useKnowledgePane:()=>null,SourceReferenceText,useSourceLocatorLabel:()=>()=> '原文'};
 const source=readFileSync(new URL('../src/UnderstandingView.js',import.meta.url),'utf8').replace(/^import[^\n]*\n/gm,'').replace('export default function UnderstandingView','function UnderstandingView');
 const Component=Function(...Object.keys(dependencies),source+';return UnderstandingView;')(...Object.values(dependencies));
 const seeks=[];
 const render=()=>{cursor=0;const tree=Component({result,seek:target=>seeks.push(target)});while(effects.length)effects.shift()();return tree;};
 const all=tree=>!tree||typeof tree!=='object'?[]:Array.isArray(tree)?tree.flatMap(all):[tree,...all(tree.props?.children)];
 const click=text=>{const node=all(render()).find(node=>node.type==='button'&&React.Children.toArray(node.props.children).includes(text));assert.ok(node,text);node.props.onClick();return render();};
 return {render,all,click,seeks};
}

test('three layers reuse immutable results, keep selected evidence and never require a request function',()=>{
 const before=structuredClone(value),reader=harness(value);
 let tree=reader.render(),html=renderToStaticMarkup(tree);
 assert.equal((html.match(/合成总述只出现一次/g)||[]).length,1);
 assert.ok(!html.includes('understanding-body'));assert.match(html,/<details class="inline-knowledge">/);
 assert.ok(!html.includes('<details class="inline-knowledge" open'));
 tree=reader.click('要点');html=renderToStaticMarkup(tree);assert.match(html,/第二个观点的完整陈述/);assert.ok(!html.includes('合成总述只出现一次'));
 tree=reader.click('原句');html=renderToStaticMarkup(tree);assert.match(html,/核对依据。/);assert.ok(!html.includes('第二个观点的完整陈述。'));
 const citation=reader.all(tree).find(node=>node.props?.className==='citation understanding-citation');citation.props.onClick();assert.deepEqual(reader.seeks,['s2']);
 reader.click('总览');tree=reader.click('要点');assert.match(renderToStaticMarkup(tree),/第二个观点的完整陈述/);
 assert.deepEqual(value,before);
});

test('switching layers restores each layer scroll position, not an automatic jump to latest output',()=>{
 const reader=harness(value),scroller={scrollTop:80};reader.render().props.ref.current={closest:()=>scroller};
 reader.click('要点');scroller.scrollTop=260;reader.click('总览');assert.equal(scroller.scrollTop,80);
 reader.click('要点');assert.equal(scroller.scrollTop,260);
});

test('navigation excludes overview, preserves all other points and refuses fabricated diagnostic time',()=>{
 const model=buildUnderstandingModel(value),items=readingNavigation(model,buildKnowledgeModel(value,model.points));
 assert.deepEqual(items.map(item=>item.id),['point-2','point-3']);
 assert.equal(items[0].title,'核对依据');assert.equal(items[0].timeLabel,'0:05–0:10');
 assert.equal(items[1].timeLabel,'无可靠时间');assert.equal(items[1].fallback,true);
});

test('completed prefix and unknown coverage cannot acquire full-analysis completion status',()=>{
 const run={state:'completed',result:value};
 assert.match(analysisReadingStatus(run).label,/待核/);
 assert.match(analysisReadingStatus({...run,coverage:{mode:'source-prefix'}}).label,/不代表全文/);
});
