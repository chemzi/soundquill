import test from 'node:test';
import assert from 'node:assert/strict';
import {loadedLimits,settingsLimits,resourceDefaults,recommendedLimits} from '../src/analysis-settings-limits.js';
test('new and null settings stay empty; loading does not apply a recommendation',()=>{
 for(const source of [{},{max_output_tokens:null},{max_output_tokens:''}]){
  const loaded=loadedLimits(source);assert.equal(loaded.max_output_tokens,'');
  assert.deepEqual(settingsLimits(loaded),{});
  assert.equal(loaded.input_budget_bytes,'');
 }
});
test('legacy values survive roundtrip and explicit clear is distinguishable from zero',()=>{
 for(const value of [512,32768,0]){const loaded=loadedLimits({max_output_tokens:value});assert.equal(loaded.max_output_tokens,value);assert.deepEqual(settingsLimits(loaded),{});}
 for(const value of ['',null,'  '])assert.equal(settingsLimits({max_output_tokens:value},['max_output_tokens']).max_output_tokens,null);
 assert.equal(settingsLimits({max_output_tokens:'512'},['max_output_tokens']).max_output_tokens,512);
 assert.equal(settingsLimits({input_budget_bytes:''},['input_budget_bytes']).input_budget_bytes,null);
});
test('only explicit stored overrides load, while effective and recommended numbers stay read-only',()=>{
 const source={...resourceDefaults,max_output_tokens:32768,resource_overrides:{input_budget_bytes:8192,idle_timeout_seconds:45},effective_limits:{...resourceDefaults,input_budget_bytes:8192},recommended_limits:{input_budget_bytes:16384}};
 const loaded=loadedLimits(source);assert.equal(loaded.input_budget_bytes,8192);assert.equal(loaded.idle_timeout_seconds,45);assert.equal(loaded.max_output_bytes,'');
 assert.deepEqual(settingsLimits(loaded),{});assert.equal(recommendedLimits(source).input_budget_bytes,16384);assert.equal(recommendedLimits(source).max_output_bytes,resourceDefaults.max_output_bytes);
 assert.equal(loadedLimits({...resourceDefaults}).input_budget_bytes,'');
});
test('an edited resource field patches alone; clearing it never clears an untouched legacy token limit',()=>{
 const loaded=loadedLimits({resource_overrides:{input_budget_bytes:8192},max_output_tokens:32768});
 assert.deepEqual(settingsLimits({...loaded,input_budget_bytes:''},new Set(['input_budget_bytes'])),{input_budget_bytes:null});
 assert.deepEqual(settingsLimits({...loaded,idle_timeout_seconds:'60'},['idle_timeout_seconds','unrecognized']),{idle_timeout_seconds:60});
});
