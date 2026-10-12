import test from 'node:test';import assert from 'node:assert/strict';
import {acceptEvent,readEvents,readGeneration} from '../src/analysis-stream.js';
test('project switch and duplicate sequence reject stale events',()=>{
 const scope={project_id:'A',session_id:'S',turn_id:'T',generation_id:'G'};
 assert.equal(acceptEvent(scope,{...scope,seq:3},2),true);
 for(const key of Object.keys(scope))assert.equal(acceptEvent(scope,{...scope,[key]:'other',seq:3},2),false);
 assert.equal(acceptEvent(scope,{...scope,seq:2},2),false);
});
test('fragmented NDJSON stream decodes UTF8 and rejects interrupted line',async()=>{
 const bytes=new TextEncoder().encode('{"text":"中文","seq":1}\n');const chunks=[bytes.slice(0,11),bytes.slice(11,15),bytes.slice(15)];const seen=[];
 const response=new Response(new ReadableStream({start(c){for(const b of chunks)c.enqueue(b);c.close();}}));
 await readEvents(response,event=>seen.push(event),new AbortController().signal);assert.deepEqual(seen,[{text:'中文',seq:1}]);
 await assert.rejects(readEvents(new Response('{"seq":1}'),()=>{},new AbortController().signal),/不完整/);
});
test('large complete events and batches preserve text beyond old 150k event cap',async()=>{
 const text='中文完整结果。'.repeat(30000),events=[{text,seq:1},{text,seq:2}];
 const body=events.map(e=>JSON.stringify(e)+'\n').join(''),seen=[];
 await readEvents(new Response(body),e=>seen.push(e),new AbortController().signal,{maxEventBytes:2097152});
 assert.deepEqual(seen,events);
 await assert.rejects(readEvents(new Response(body),()=>{},new AbortController().signal,{maxEventBytes:1024}),/预算/);
});
test('incomplete UTF8 is rejected instead of silently replacing Chinese bytes',async()=>{
 const raw=new Uint8Array([123,34,120,34,58,34,228,184]);
 await assert.rejects(readEvents(new Response(raw),()=>{},new AbortController().signal));
});
test('aggregate failed terminal uses bounded authoritative document retrieval',async()=>{
 const scope={project_id:'P',session_id:'S',turn_id:'T',generation_id:'G'};
 const partial_result={verified_reports:Array.from({length:8},()=>({points:[{claim:'a'.repeat(60000),citations:[]}]})),complete:false};
 const document={...scope,state:'failed',result:null,partial_result};
 const oldTerminal={...scope,seq:4,type:'failed',partial_result},limit=65536*6+65536;
 await assert.rejects(readEvents(new Response(JSON.stringify(oldTerminal)+'\n'),()=>{},new AbortController().signal,{maxEventBytes:limit}),/预算/);
 const fetched=await readGeneration(new Response(JSON.stringify(document)),scope,new AbortController().signal);
 assert.equal(fetched.state,'failed');assert.equal(fetched.partial_result.verified_reports.length,8);
 await assert.rejects(readGeneration(new Response(JSON.stringify(document)),scope,new AbortController().signal,{maxBytes:1024}),/预算/);
 await assert.rejects(readGeneration(new Response(JSON.stringify({...document,project_id:'other'})),scope,new AbortController().signal),/身份/);
});
