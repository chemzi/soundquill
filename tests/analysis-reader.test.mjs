import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import AnalysisContent from '../src/AnalysisContent.js';
import {markdownBlocks,safeLink} from '../src/analysis-markdown.js';
import {analysisReadingStatus,nearLatest} from '../src/analysis-reader-state.js';

test('existing answer renders semantic headings, ordered/unordered lists and an aligned table',()=>{
 const text='# 阅读结论\n\n- **事实**来自原文\n- 不确定性保留\n\n3. 核对来源\n4. 再作判断\n\n| 项目 | 依据 |\n| :--- | ---: |\n| 结论 | 原文 |';
 const html=renderToStaticMarkup(React.createElement(AnalysisContent,{text}));
 assert.match(html,/<h3>阅读结论<\/h3>/);assert.match(html,/<strong>事实<\/strong>/);assert.match(html,/<ol start="3">/);
 assert.match(html,/<th scope="col" style="text-align:right">依据<\/th>/);assert.equal((html.match(/<li>/g)||[]).length,4);
});
test('raw HTML, images and executable or credential-bearing URLs cannot become active content',()=>{
 const text='<script>alert(1)</script> <img src=x onerror=alert(1)>\n\n[x](javascript:alert(1)) [y](data:text/html;base64,a) [z](https://user:pass@example.com/)';
 const html=renderToStaticMarkup(React.createElement(AnalysisContent,{text}));
 assert.ok(!/<script|<img|<iframe|href=/.test(html));assert.match(html,/&lt;script&gt;/);
 for(const url of ['javascript:alert(1)','data:text/html,a','file:///C:/private','https://a\n.example','https://user:pass@example.com','//example.com'])assert.equal(safeLink(url),null);
 assert.equal(safeLink('https://example.com/a'),'https://example.com/a');
});
test('escaped pipes and code cells keep their table data, incomplete tables stay readable',()=>{
 const blocks=markdownBlocks('| 名称 | 值 |\n| --- | --- |\n| a\\|b | `x|y` |');
 assert.deepEqual(blocks[0].rows,[['a|b','`x|y`']]);
 assert.equal(markdownBlocks('| 名称 | 值 |\n| 未完成')[0].type,'paragraph');
 const long='中文原文'.repeat(20000);assert.equal(markdownBlocks(long)[0].text,long);
});
test('a delta or a terminal notification without its saved result is never a completed conclusion',()=>{
 const first=analysisReadingStatus({state:'running',stage:'generating'},null,true);assert.match(first.detail,/尚未核对/);assert.ok(!first.label.includes('完成'));
 const waiting=analysisReadingStatus({state:'completed',result:null},null);assert.match(waiting.label,/正在读取/);
 assert.equal(analysisReadingStatus({state:'completed',result:{points:[]},coverage:{mode:'full'}},null).label,'分析已完成');
 assert.match(analysisReadingStatus({state:'interrupted'},null).detail,/不会重新提交/);
});
test('automatic following stops for a reader who scrolled up and resumes only near the latest content',()=>{
 assert.equal(nearLatest({scrollTop:200,scrollHeight:2000,clientHeight:600}),false);
 assert.equal(nearLatest({scrollTop:1380,scrollHeight:2000,clientHeight:600}),true);
 assert.equal(nearLatest({scrollTop:0,scrollHeight:400,clientHeight:600}),true);
});
