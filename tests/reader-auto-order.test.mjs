import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {sameReaderSource} from '../src/reader-frame-session.js';
const code=readFileSync(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');
const refresh=code.slice(code.indexOf(' async function refresh('),code.indexOf(' useEffect(()=>{active.current=true;'));
const factory=(...args)=>new Function('sameReaderSource','pendingLocation','request','job','active','readSeq','accepted','latest','autoChecked','setSource','post','setLoading','setConsent','setReadError',refresh+';return refresh;')(sameReaderSource,{current:null},...args,()=>{});
test('old ensure cannot overwrite a newer GET/batch',async()=>{
 let resolveEnsure;const pending=new Promise(r=>resolveEnsure=r),posted=[],latest={current:null};let reads=0;
 const source={revision:'r'};const active={current:true},accepted={current:0};
 const request=async path=>path.endsWith('/ensure')?pending:{source,analysis:++reads===1?null:{batchId:'new',seq:10}};
 const run=factory(request,{id:'p'},active,{current:0},accepted,latest,{current:null},()=>{},x=>posted.push(x),()=>{},()=>{});
 const old=run();await Promise.resolve();await run();
 resolveEnsure({source,analysis:{batchId:'old',seq:1},automatic:'started'});await old;
 assert.equal(latest.current.analysis.batchId,'new');
 assert.deepEqual(posted.filter(x=>x.analysis).map(x=>x.analysis.batchId),['new']);
});
test('automatic budget confirmation is only shown for the server long-text result',async()=>{
 const shown=[];const source={revision:'r'};
 const request=async path=>path.endsWith('/ensure')?{source,automatic:'budget_required',budget:{characters:100001}}:{source,analysis:null};
 const run=factory(request,{id:'p'},{current:true},{current:0},{current:0},{current:null},{current:null},()=>{},()=>{},()=>{},x=>shown.push(x));
 await run();await run();assert.deepEqual(shown,[{budget:{characters:100001}}]);
});

test('a valid location requested before reader ready is consumed once after readiness',()=>{
 const body=code.slice(code.indexOf(' function deliverLocation()'),code.indexOf(' useImperativeHandle('));
 const pending={current:{sourceRevision:'r',sourceId:'u',sentenceId:'s'}},latest={current:{source:{revision:'r'}}},sent=[];let ready=false;
 const deliver=Function('pendingLocation','latest','post',body+';return deliverLocation;')(pending,latest,value=>{if(!ready)return false;sent.push(value);return true;});
 assert.equal(deliver(),false);assert.equal(pending.current.sentenceId,'s');ready=true;
 assert.equal(deliver(),true);assert.equal(pending.current,null);assert.equal(deliver(),false);assert.equal(sent.length,1);assert.equal(sent[0].sentenceId,'s');
});

test('a queued location cannot be delivered into a newer source revision',()=>{
 const body=code.slice(code.indexOf(' function deliverLocation()'),code.indexOf(' useImperativeHandle('));
 const pending={current:{sourceRevision:'old',sourceId:'u',sentenceId:'s'}},latest={current:{source:{revision:'new'}}};
 const deliver=Function('pendingLocation','latest','post',body+';return deliverLocation;')(pending,latest,()=>assert.fail('stale location must not be posted'));
 assert.equal(deliver(),false);assert.equal(pending.current,null);
});
