import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const code=readFileSync(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');
const refresh=code.slice(code.indexOf(' async function refresh('),code.indexOf(' useEffect(()=>{active.current=true;'));
const factory=new Function('request','job','active','readSeq','accepted','latest','autoChecked','setSource','post','setLoading','setConsent',refresh+';return refresh;');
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
