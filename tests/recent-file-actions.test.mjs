import test from 'node:test';
import assert from 'node:assert/strict';
import {trashSourceRecord} from '../src/recent-file-actions.js';
const available={status:'available',can_trash:true,path:'C:\\public\\source.wav'};
test('record removal follows a fresh source check and confirmed recycle success',async()=>{
 const calls=[];await trashSourceRecord({id:'public',request:async(path,options)=>{calls.push(options?.method||'GET');return available;},invoke:async(command,value)=>{calls.push(command);assert.equal(value.path,available.path);return {status:'trashed'};}});
 assert.deepEqual(calls,['GET','native_trash_file','DELETE']);
});
for(const result of ['cancelled','failed'])test(`${result} recycle never removes a record`,async()=>{
 const methods=[];const run=()=>trashSourceRecord({id:'public',request:async(path,options)=>{methods.push(options?.method||'GET');return available;},invoke:async()=>{if(result==='failed')throw Error('回收站不可用');return {status:'cancelled'};}});
 if(result==='failed')await assert.rejects(run,/回收站不可用/);else assert.deepEqual(await run(),{status:'cancelled'});
 assert.deepEqual(methods,['GET']);
});
for(const status of ['unknown','missing','changed'])test(`${status} original source cannot trigger native deletion`,async()=>{
 let native=0,removed=0;await assert.rejects(()=>trashSourceRecord({id:'public',request:async(path,options)=>{if(options)removed++;return {...available,status,message:'原文件身份不可用'};},invoke:async()=>{native++;}}),/身份不可用/);
 assert.equal(native,0);assert.equal(removed,0);
});
test('a record failure after recycling reports the distinct two-step outcome',async()=>{
 await assert.rejects(()=>trashSourceRecord({id:'public',request:async(path,options)=>{if(options)throw Error('记录正在处理中');return available;},invoke:async()=>({status:'trashed'})}),/原文件已移至回收站，记录尚未移除/);
});
