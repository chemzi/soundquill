import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import UnderstandingView from '../src/UnderstandingView.js';
import {buildUnderstandingModel,sourceTime} from '../src/understanding-model.js';

const citation=(overrides={})=>({segment_id:'seg000001',start:7.25,end:12,quote:'公开合成来源：原始内容应当保留。',...overrides});
const point=(claim,citations=[citation()])=>({claim,citations});
const render=props=>renderToStaticMarkup(React.createElement(UnderstandingView,props));

test('the reading projection keeps complete claims, uncertainty, original order and citation objects intact',()=>{
 const first=citation(),second=citation({segment_id:'seg000002',start:24});
 const result=Object.freeze({points:Object.freeze([Object.freeze(point('# 原始标题\n\n第一项**原文**。',[first,second])),Object.freeze(point('第二项原文。',[]))]),uncertainty:'  原始限制\n仍需核对。  '});
 const model=buildUnderstandingModel(result);
 assert.deepEqual(model.points.map(item=>item.claim),result.points.map(item=>item.claim));
 assert.equal(model.points[0].citations[0].original,first);assert.equal(model.points[0].citations[1].original,second);
 assert.equal(model.uncertainty,result.uncertainty);assert.equal(model.citationCount,2);
 assert.deepEqual(model.points.map(item=>item.number),[1,2]);
});

test('topic structure is used only when every point supplies its own explicit Markdown heading',()=>{
 const titles=buildUnderstandingModel({points:[point('# 背景\n\n背景原文。'),point('## 证据\n\n证据原文。')]});
 assert.equal(titles.structureLabel,'主题结构');assert.deepEqual(titles.points.map(item=>item.title),['背景','证据']);
 const mixed=buildUnderstandingModel({points:[point('# 明确标题\n\n原文。'),point('这里没有标题，也没有声明主题关系。')]});
 assert.equal(mixed.structureLabel,'要点索引');assert.equal(mixed.points[1].title,'要点 2');
 assert.equal(mixed.points[1].excerpt,'这里没有标题，也没有声明主题关系。');
});

test('navigation excerpts are literal shortened source text and do not replace full content',()=>{
 const body='这是公开合成的长要点原文。'.repeat(70),claim='# 长标题\n\n'+body+'\n\n## 后续标题\n\n剩余内容同样保留。';
 const item=buildUnderstandingModel({points:[point(claim)]}).points[0];
 assert.equal(item.claim,claim);assert.ok(item.excerpt.endsWith('…'));assert.equal(item.excerpt.slice(0,-1),body.slice(0,112));
 const html=render({result:{points:[point(claim)]}});assert.ok(html.includes('剩余内容同样保留。'));assert.ok(html.includes(body));
});

test('diagnostic source_locator is authoritative and model-supplied timestamps cannot fill its gaps',()=>{
 const model=buildUnderstandingModel({points:[point('已核对的部分观点。',[
  citation({start:999,source_locator:{segment_id:'verified-segment'}}),
  citation({start:888,source_locator:{segment_id:'verified-timed',start:13.75}}),
  citation({start:777,source_locator:null}),citation({start:666,source_locator:{start:55}})])]},{scope:'partial'});
 const sources=model.points[0].citations;
 assert.equal(sources[0].target,'verified-segment');assert.equal(sources[0].timeLabel,null);
 assert.equal(sources[1].target,13.75);assert.equal(sources[1].timeLabel,'0:13');assert.equal(sources[2].target,null);assert.equal(sources[3].target,null);
 assert.equal(model.scope,'partial');assert.equal(model.scopeLabel,'部分内容');
});

test('negative, missing and nonfinite times fall back only to an existing segment identifier',()=>{
 const sources=buildUnderstandingModel({points:[point('定位边界。',[
  citation({start:-1}),citation({start:Infinity}),citation({start:undefined}),citation({start:NaN,segment_id:''}),citation({start:0,segment_id:''})])]}).points[0].citations;
 assert.deepEqual(sources.map(item=>item.target),['seg000001','seg000001','seg000001',null,0]);
 assert.deepEqual(sources.map(item=>item.timeLabel),[null,null,null,null,'0:00']);
 assert.equal(sourceTime(3723.9),'1:02:03');assert.equal(sourceTime(null),null);assert.equal(sourceTime(-4),null);
});

test('unknown scope does not acquire a full-scope or completed badge',()=>{
 for(const scope of ['partial','unknown','opening','unrecognized']){
  const html=render({result:{points:[point('公开合成的部分材料。')]},scope});
  assert.ok(!html.includes('全文资料'));assert.ok(!html.includes('已完成'));
 }
 assert.match(render({result:{points:[point('全文资料。')]}}),/全文资料/);
});

test('empty and single-point results avoid an unnecessary navigation graph while preserving limitations',()=>{
 const empty=render({result:{points:[],uncertainty:'公开合成资料不足。'}});
 assert.match(empty,/暂无可展示的已保存要点/);assert.match(empty,/公开合成资料不足/);assert.ok(!empty.includes('<nav'));
 const single=render({result:{points:[point('只有一个完整观点。',[])]}});
 assert.ok(!single.includes('<nav'));assert.match(single,/只有一个完整观点/);assert.match(single,/此要点未附可定位来源/);
});

test('large results and citation sets are bounded on first render with every original item retained by the model',()=>{
 const result={points:Array.from({length:4096},(_,index)=>point(`公开合成观点 ${index+1}。`,index===0?Array.from({length:100},(_,i)=>citation({start:i,segment_id:`source-${i}`})):[]))};
 const model=buildUnderstandingModel(result);assert.equal(model.points.length,4096);assert.equal(model.points[4095].claim,'公开合成观点 4096。');
 assert.equal(model.points[0].citations.length,100);
 const html=render({result,seek:()=>{}});
 assert.equal((html.match(/class="understanding-index-item"/g)||[]).length,8);
 assert.equal((html.match(/<figure>/g)||[]).length,6);assert.match(html,/还有 4088 个/);assert.match(html,/还有 94 条/);
});

test('the source relationship shows the exact selected point citations and all source text remains available',()=>{
 const quote='公开合成长引文，展开后保持完整文字。'.repeat(30),html=render({result:{points:[point('第一条观点。',[citation({quote})]),point('第二条观点。',[citation({quote:'第二条的来源。'})])]},seek:()=>{}});
 assert.ok(!html.includes('understanding-source-link'));assert.match(html,/论证与来源/);assert.ok(html.includes(quote));
 assert.ok(!html.includes('第二条的来源。'));assert.match(html,/0:07 定位原文/);
 assert.match(html,/aria-current="true"/);assert.match(html,/aria-controls=/);
});

test('unlocatable citations keep their quotes and never become dead or fabricated seek buttons',()=>{
 const html=render({result:{points:[point('仍保留观点。',[citation({start:undefined,segment_id:undefined,quote:'仍保留这段原文。'})])]},seek:()=>{}});
 assert.match(html,/仍保留这段原文/);assert.match(html,/暂无可定位位置/);assert.ok(!html.includes('understanding-citation'));
});

test('existing safe Markdown rendering escapes raw HTML and rejects executable links in claims and quotations',()=>{
 const html=render({result:{points:[point('<script>公开合成</script> [危险链接](javascript:alert(1))',[citation({quote:'<img src=x onerror=alert(1)>'})])],uncertainty:'<iframe>限制原文</iframe>'},seek:()=>{}});
 assert.ok(!/<script|<img|<iframe|href="javascript:/.test(html));assert.match(html,/&lt;script&gt;/);assert.match(html,/&lt;img/);assert.match(html,/&lt;iframe&gt;/);
});
