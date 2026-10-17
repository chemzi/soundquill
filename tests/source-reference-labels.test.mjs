import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import AnalysisContent from '../src/AnalysisContent.js';
import UnderstandingView from '../src/UnderstandingView.js';
import {SourceReferencesProvider} from '../src/SourceReferenceText.js';
import {buildSourceReferenceIndex,sourceLocatorLabel,sourceReferenceText} from '../src/source-reference-labels.js';
const segments=[{segment_id:'seg000022',start:0,text:'公开样本'},{segment_id:'seg000042',start:83,text:'有时间'},{segment_id:'seg000003',text:'无时间'}];
test('display uses actual source order/time, handles zero and never fabricates a missing timestamp',()=>{
 const before=structuredClone(segments),index=buildSourceReferenceIndex(segments);
 assert.equal(sourceReferenceText('依据（seg000022、seg000042）和seg000003。',index),'依据（0:00 原文、1:23 原文）和原文第3段。');
 assert.equal(sourceLocatorLabel({segment_id:'seg000042',start:10,source_locator:{segment_id:'seg000042'}},index),'原文第2段');
 assert.equal(sourceLocatorLabel({segment_id:'seg000042',start:10,source_locator:{segment_id:'seg000042',start:0}},index),'0:00 原文');
 assert.equal(sourceLocatorLabel({start:999,source_locator:{start:7}},index),'原文片段');
 assert.equal(sourceLocatorLabel('seg000099',index),'原文片段99（来源待核）');
 assert.equal(sourceReferenceText('xseg000022 seg000022x seg000022_more',index),'xseg000022 seg000022x seg000022_more');
 assert.deepEqual(segments,before);
});
test('complete understanding reading path preserves fenced raw IDs while prose uses source labels',()=>{
 const result={points:[{claim:'依据seg000022。\n\n```json\n{"segment_id":"seg000022"}\n```',citations:[]}],uncertainty:'未改变原响应。'};
 const before=structuredClone(result),html=renderToStaticMarkup(React.createElement(SourceReferencesProvider,{segments},React.createElement(UnderstandingView,{result})));
 assert.match(html,/<p>依据0:00 原文。<\/p>/);assert.match(html,/<pre><code>.*seg000022.*<\/code><\/pre>/s);assert.deepEqual(result,before);
});
test('markdown headings, paragraphs, lists, tables and inline emphasis project IDs without rewriting the raw response or code block',()=>{
 const text='# seg000022\n\n**seg000042**（seg000003）\n\n- seg000022\n\n| 来源 | 判断 |\n| --- | --- |\n| seg000042 | 合成 |\n\n```json\n{"segment_id":"seg000022"}\n```';
 const original=text;
 const html=renderToStaticMarkup(React.createElement(SourceReferencesProvider,{segments},React.createElement(AnalysisContent,{text})));
 assert.match(html,/<h3>0:00 原文<\/h3>/);assert.match(html,/<strong>1:23 原文<\/strong>（原文第3段）/);
 assert.match(html,/<li>0:00 原文<\/li>/);assert.match(html,/<td[^>]*>1:23 原文<\/td>/);
 assert.match(html,/segment_id.*seg000022/);assert.equal(text,original);
});
