import test from 'node:test';
import assert from 'node:assert/strict';
import {loadedLimits,settingsLimits,resourceDefaults} from '../src/analysis-settings-limits.js';
test('new and null settings stay empty; loading does not apply a recommendation',()=>{
 for(const source of [{},{max_output_tokens:null},{max_output_tokens:''}]){
  const loaded=loadedLimits(source);assert.equal(loaded.max_output_tokens,'');
  assert.equal(settingsLimits(loaded).max_output_tokens,null);
  assert.equal(loaded.input_budget_bytes,resourceDefaults.input_budget_bytes);
 }
});
test('legacy values survive roundtrip and explicit clear is distinguishable from zero',()=>{
 for(const value of [512,32768,0])assert.equal(settingsLimits(loadedLimits({max_output_tokens:value})).max_output_tokens,value);
 for(const value of ['',null,'  '])assert.equal(settingsLimits({...resourceDefaults,max_output_tokens:value}).max_output_tokens,null);
 assert.equal(settingsLimits({...resourceDefaults,max_output_tokens:'512'}).max_output_tokens,512);
 assert.equal(settingsLimits({...resourceDefaults,input_budget_bytes:'',max_output_tokens:''}).input_budget_bytes,'');
});
