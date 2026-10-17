import test from 'node:test';import assert from 'node:assert/strict';
import {roleQuestion} from '../src/analysis-actions.js';
test('one-click roles and a custom template produce distinct scoped questions',()=>{
 const values=['analyst','summary','review','challenge'].map(id=>roleQuestion({id,name:id}));
 assert.equal(new Set(values).size,4);assert.ok(values.every(v=>v.includes('当前范围')&&v.length>15));
 assert.match(roleQuestion({id:'custom',name:'我的模板'}),/我的模板/);
});
test('ordinary video summaries condition action items on explicit source content, keeping other roles distinct',()=>{
 const summary=roleQuestion({id:'summary'});assert.match(summary,/主题、核心观点与原文依据/);assert.match(summary,/仅在原文明示任务或下一步时/);assert.match(summary,/不适用的栏目直接省略/);assert.doesNotMatch(summary,/核心要点、结论与待办/);
 assert.match(roleQuestion({id:'review'}),/审核/);assert.match(roleQuestion({id:'challenge'}),/质疑/);assert.match(roleQuestion({id:'analyst'}),/事实和推断/);
});
