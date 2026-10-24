import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

// Exercise the actual component refresh body with deferred local GETs.
const code=readFileSync(new URL('../src/ApiSettings.jsx',import.meta.url),'utf8');
const body=code.match(/async function refreshExternal\(\)\{([\s\S]*?)\n \}/)[1];
const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
const invoke=new AsyncFunction('request','mounted','sequence','setExternal','saveLock','externalRequest',body);
function setup(){
 const responses=[],shown=[],sequence={current:0},mounted={current:true},saveLock={current:false},externalRequest={current:0};
 const request=()=>new Promise((resolve,reject)=>responses.push({resolve,reject}));
 return {responses,shown,sequence,mounted,saveLock,run:()=>invoke(request,mounted,sequence,v=>shown.push(v),saveLock,externalRequest)};
}
const snapshot=(state,request_sequence)=>({external_observation:{state,request_sequence}});

test('new failure wins over old successful snapshot',async()=>{
 const f=setup(),old=f.run(),fresh=f.run();
 f.responses[1].resolve(snapshot('failed',2));await fresh;
 f.responses[0].resolve(snapshot('succeeded',1));await old;
 assert.deepEqual(f.shown,[snapshot('failed',2)]);
});
test('same backend request: old pending cannot replace terminal snapshot',async()=>{
 const f=setup(),old=f.run(),fresh=f.run();
 f.responses[1].resolve(snapshot('succeeded',5));await fresh;
 f.responses[0].resolve(snapshot('pending',5));await old;
 assert.deepEqual(f.shown,[snapshot('succeeded',5)]);
});
test('old GET rejection cannot clear a newer result, latest rejection does clear it',async()=>{
 const f=setup(),old=f.run(),fresh=f.run();
 f.responses[1].resolve(snapshot('failed',5));await fresh;
 f.responses[0].reject(Error('synthetic'));await old;
 assert.deepEqual(f.shown,[snapshot('failed',5)]);
 const next=f.run();f.responses[2].reject(Error('synthetic'));await next;
 assert.equal(f.shown.at(-1),null);
});
test('edit, unmount and save gates still reject stale refreshes',async()=>{
 for(const change of [f=>f.sequence.current++,f=>f.mounted.current=false]){
  const f=setup(),pending=f.run();change(f);f.responses[0].resolve(snapshot('succeeded',1));await pending;
  assert.deepEqual(f.shown,[]);
 }
 const f=setup();f.saveLock.current=true;await f.run();assert.equal(f.responses.length,0);
});
