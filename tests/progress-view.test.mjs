import test from 'node:test';
import assert from 'node:assert/strict';
import {countProgress} from '../src/progress-view.js';
test('counts express current stage only; zero remains determinate',()=>{
 assert.deepEqual(countProgress(0,4),{completed:0,total:4,percent:0});
 assert.deepEqual(countProgress(2,4),{completed:2,total:4,percent:50});
 assert.deepEqual(countProgress(4,4),{completed:4,total:4,percent:100});
});
test('unknown, malformed, negative and out-of-range totals never fabricate percentages',()=>{
 for(const [completed,total] of [[0,null],[1,undefined],[1,0],[-1,3],[4,3],[1.5,3],[1,3.5],['1',3],[NaN,3],[1,Infinity]])assert.equal(countProgress(completed,total),null);
});
