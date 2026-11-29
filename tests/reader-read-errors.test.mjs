import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {sameReaderSource} from '../src/reader-frame-session.js';
const code=readFileSync(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');
const body=code.slice(code.indexOf(' async function refresh('),code.indexOf(' useEffect(()=>{active.current=true;'));
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
function harness(request){
 const errors={read:'',operation:'用户操作失败'},latest={current:null},seq={current:0},active={current:true};
 const refresh=Function('sameReaderSource','pendingLocation','request','job','active','readSeq','accepted','latest','autoChecked','setSource','post','setLoading','setConsent','setReadError','setError',body+';return refresh;')(sameReaderSource,{current:null},request,{id:'p'},active,seq,{current:0},latest,{current:null},()=>{},()=>{},()=>{},()=>{},v=>errors.read=v,v=>errors.operation=v);
 return {refresh,errors,latest,active,seq};
}
const value=n=>({source:{revision:'r'},analysis:{batchId:String(n),seq:n}});
test('current read recovery clears only the read error and retains operation error',async()=>{
 let fail=true;const h=harness(async()=>{if(fail)throw Error('读取失败');return value(2);});
 await h.refresh();assert.equal(h.errors.read,'读取失败');fail=false;await h.refresh();
 assert.equal(h.errors.read,'');assert.equal(h.errors.operation,'用户操作失败');assert.equal(h.latest.current.analysis.seq,2);
});
test('new failure cannot be erased by an older successful response',async()=>{
 const first=deferred(),second=deferred();let calls=0;const h=harness(()=>++calls===1?first.promise:second.promise);
 const a=h.refresh(),b=h.refresh();second.reject(Error('最新读取失败'));await b;first.resolve(value(1));await a;
 assert.equal(h.errors.read,'最新读取失败');assert.equal(h.latest.current,null);
});
test('new success cannot be overwritten by an older failed response',async()=>{
 const first=deferred(),second=deferred();let calls=0;const h=harness(()=>++calls===1?first.promise:second.promise);
 const a=h.refresh(),b=h.refresh();second.resolve(value(2));await b;first.reject(Error('旧读取失败'));await a;
 assert.equal(h.errors.read,'');assert.equal(h.latest.current.analysis.seq,2);
});
test('unmounted or changed project ignores late errors and successful content',async()=>{
 const pending=deferred();const h=harness(()=>pending.promise);const a=h.refresh();h.active.current=false;h.seq.current++;
 pending.reject(Error('已离开项目'));await a;assert.equal(h.errors.read,'');assert.equal(h.latest.current,null);
});
