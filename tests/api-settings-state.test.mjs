import test from 'node:test';
import assert from 'node:assert/strict';
import {saveAnalysisSettings,settingsMessages} from '../src/api-settings-state.js';

test('only local acknowledgement ends saving; one POST and no model request',async()=>{
 let release;const pending=new Promise(resolve=>release=resolve),states=[],calls=[];
 const request=(path,options)=>{calls.push({path,options});return pending;};
 const result=saveAnalysisSettings(request,{api_key:'synthetic-only'},state=>states.push(state));
 assert.deepEqual(states,['saving']);assert.equal(calls.length,1);
 assert.equal(calls[0].path,'/api/settings/analysis');assert.equal(calls[0].options.method,'POST');
 release({configured:true,completion_url:'https://example.invalid/v1/chat/completions'});
 assert.equal((await result).configured,true);assert.deepEqual(states,['saving','saved']);
 assert.match(settingsMessages.saved,/尚未请求或验证外部 API/);
});

test('rejected, malformed and unconfigured acknowledgement never report saved or echo errors',async()=>{
 const secret='synthetic-reflected-value';
 for(const request of [async()=>{throw Error(secret);},async()=>({configured:false}),async()=>({configured:true}),async()=>null]){
  const states=[];const value=await saveAnalysisSettings(request,{api_key:secret},s=>states.push(s));
  assert.equal(value,null);assert.deepEqual(states,['saving','failed']);
  assert.equal(states.map(s=>settingsMessages[s]).join('').includes(secret),false);
 }
});

test('a failed save can be retried explicitly and static edits have a separate unsaved label',async()=>{
 const states=[];await saveAnalysisSettings(async()=>{throw Error('offline');},{},s=>states.push(s));
 await saveAnalysisSettings(async()=>({configured:true,completion_url:'https://example.invalid/chat/completions'}),{},s=>states.push(s));
 assert.deepEqual(states,['saving','failed','saving','saved']);assert.match(settingsMessages.dirty,/尚未保存/);
});
