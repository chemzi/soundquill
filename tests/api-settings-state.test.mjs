import test from 'node:test';
import assert from 'node:assert/strict';
import {saveAnalysisSettings,settingsMessages,externalStatusMessage} from '../src/api-settings-state.js';

test('only local acknowledgement ends saving; one POST and no model request',async()=>{
 let release;const pending=new Promise(resolve=>release=resolve),states=[],calls=[];
 const request=(path,options)=>{calls.push({path,options});return pending;};
 const result=saveAnalysisSettings(request,{api_key:'synthetic-only'},state=>states.push(state));
 assert.deepEqual(states,['saving']);assert.equal(calls.length,1);
 assert.equal(calls[0].path,'/api/settings/analysis');assert.equal(calls[0].options.method,'POST');
 release({configured:true,completion_url:'https://example.invalid/v1/chat/completions'});
 assert.equal((await result).configured,true);assert.deepEqual(states,['saving','saved']);
 assert.match(settingsMessages.saved,/不会因此请求外部 API/);
});

test('external status is explicit and bound to saved destination and generation',()=>{
 const config={configured:true,text_upload_approved:true,destination_fingerprint:'target',authorization_generation:7};
 assert.match(externalStatusMessage(config),/尚无/);
 config.external_observation={state:'succeeded',destination_fingerprint:'target',authorization_generation:7};
 assert.match(externalStatusMessage(config),/已返回，且通过结构/);
 config.external_observation.state='failed';assert.match(externalStatusMessage(config),/失败/);
 config.external_observation.state='invalid';assert.match(externalStatusMessage(config),/未通过结构/);
 config.external_observation.state='timeout';assert.match(externalStatusMessage(config),/超时/);
 config.external_observation.state='succeeded';config.authorization_generation=8;assert.match(externalStatusMessage(config),/尚无/);
 config.authorization_generation=7;config.destination_fingerprint='other';assert.match(externalStatusMessage(config),/尚无/);
 config.text_upload_approved=false;assert.match(externalStatusMessage(config),/未启用/);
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
