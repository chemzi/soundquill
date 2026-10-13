import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {engineStatusText} from '../src/engine-status.js';
import {recoveryMessage} from '../src/asr-recovery.js';

test('unknown health is checking; only an explicit ready result means configuration ready',()=>{
 assert.equal(engineStatusText(null),'本地引擎配置检测中');
 assert.equal(engineStatusText(undefined),'本地引擎配置检测中');
 for(const health of [{ready:false},{}, {ready:'true'}])assert.equal(engineStatusText(health),'本地引擎配置未就绪');
 assert.equal(engineStatusText({ready:true}),'本地引擎配置就绪');
});

test('ready engine configuration never overrides checking or unconfirmed task safety',()=>{
 for(const safety of [
  {status:'checking',scope_resolved:false,can_start_new_task:false},
  {status:'unconfirmed',scope_resolved:false,can_start_new_task:false},
  {status:'resolved_blocked',scope_resolved:true,can_start_new_task:false},
  {status:'resolved',scope_resolved:false,can_start_new_task:true},
  {status:'resolved',scope_resolved:true,can_start_new_task:false},
 ]){
  const displayed=engineStatusText({ready:true})+'；'+recoveryMessage(safety);
  assert.match(displayed,/引擎配置就绪/);
  assert.match(displayed,/不能开始新转写|新转写仍被阻止/);
  assert.doesNotMatch(displayed,/本地转写已就绪|可以开始新任务/);
 }
});

test('engine configuration and resolved task scope remain separate for all health states',()=>{
 const safety={status:'resolved',scope_resolved:true,can_start_new_task:true};
 for(const health of [null,{ready:false},{ready:true}]){
  const displayed=engineStatusText(health)+'；'+recoveryMessage(safety);
  assert.match(displayed,/本地引擎配置/);
  assert.match(displayed,/本次转写仍失败.*可以开始新任务/);
  assert.doesNotMatch(displayed,/本地转写已就绪/);
 }
 // With no recovery data, the engine label makes no task-permission assertion.
 assert.doesNotMatch(engineStatusText({ready:true}),/可以开始|可转写|转写已就绪/);
});

test('real toolbar uses the configuration label and keeps the independent safety component',()=>{
 const source=readFileSync(new URL('../src/main.jsx',import.meta.url),'utf8');
 assert.match(source,/aria-label="本地引擎配置状态"[^>]*>\{engineStatusText\(health\)\}/);
 assert.match(source,/是否允许转写以任务安全状态为准/);
 assert.match(source,/<ASRRecoveryStatus job=\{job\}/);
 assert.doesNotMatch(source,/本地转写已就绪/);
});
