import test from 'node:test';
import assert from 'node:assert/strict';
import {recoveryMessage,recoveryDeadline,pollRecovery} from '../src/asr-recovery.js';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
test('success text requires resolved proof state and global permission',()=>{
 assert.match(recoveryMessage({status:'resolved',scope_resolved:true,can_start_new_task:true}),/可以开始新任务/);
 assert.doesNotMatch(recoveryMessage({status:'resolved',scope_resolved:false,can_start_new_task:true}),/可以开始新任务/);
 assert.match(recoveryMessage({status:'resolved_blocked',scope_resolved:true}),/未确认的安全门禁/);
});
test('a manual clearance is acknowledged as user confirmation',()=>{
 assert.match(recoveryMessage({status:'user_cleared'}),/按你的确认解除/);
 assert.match(recoveryMessage({status:'resolved_blocked',cleared_at:'2026-11-30T07:00:00+00:00'}),/其他安全锁仍阻止/);
});
test('budget caps at thirty seconds and same attempt cannot renew it',()=>{
 const first=recoveryDeadline(null,'job:attempt',{poll_remaining_ms:999999},100);
 assert.equal(first.deadline,35100);
 assert.equal(recoveryDeadline(first,'job:attempt',{poll_remaining_ms:30000},99999),first);
});
test('poll is single flight, ends after proof arrives and rejects stale acceptance',async()=>{
 let active=0,max=0,reads=0,accepted=0;
 const stop=pollRecovery({deadline:Date.now()+200,interval:2,timeout:100,
  read:async()=>{reads++;active++;max=Math.max(max,active);await wait(8);active--;return {asr_recovery:{status:reads===2?'resolved':'checking'}};},
  accept:()=>{accepted++;return true;}});
 await wait(65);stop();assert.equal(max,1);assert.equal(reads,2);assert.equal(accepted,2);
 let staleReads=0;
 const end=pollRecovery({deadline:Date.now()+100,interval:1,read:async()=>{staleReads++;return {asr_recovery:{status:'checking'}};},accept:()=>false});
 await wait(20);end();assert.equal(staleReads,1);
});
test('three read failures stop without claiming recovery',async()=>{
 let calls=0,errors=0;
 const end=pollRecovery({deadline:Date.now()+100,interval:1,read:async()=>{calls++;throw Error('controlled');},accept:()=>assert.fail(),onError:()=>errors++});
 await wait(30);end();assert.equal(calls,3);assert.equal(errors,1);
});
test('deadline aborts pending request and no late response is accepted',async()=>{
 let signal,accepts=0,reads=0,reason;
 const end=pollRecovery({deadline:Date.now()+15,timeout:100,read:async s=>{signal=s;reads++;await wait(45);return {asr_recovery:{status:'resolved'}};},accept:()=>{accepts++;return true;},onStop:value=>reason=value});
 await wait(70);end();assert.equal(reads,1);assert.ok(signal.aborted);assert.equal(accepts,0);assert.equal(reason,'deadline');
});
