import test from 'node:test';import assert from 'node:assert/strict';
import {roleQuestion} from '../src/analysis-actions.js';
test('one-click roles and a custom template produce distinct scoped questions',()=>{
 const values=['analyst','summary','review','challenge'].map(id=>roleQuestion({id,name:id}));
 assert.equal(new Set(values).size,4);assert.ok(values.every(v=>v.includes('当前范围')&&v.length>15));
 assert.match(roleQuestion({id:'custom',name:'我的模板'}),/我的模板/);
});
