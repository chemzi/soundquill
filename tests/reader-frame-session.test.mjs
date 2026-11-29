import {readerAssetUrl} from '../src/reader-asset-url.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {bilingual,t} from '../src/i18n/index.js';
import {transformWithOxc} from 'vite';
import {createReaderFrameSession,READER_FRAME_TIMEOUT_MS,READER_FRAME_TRACE_LIMIT,sameReaderSource} from '../src/reader-frame-session.js';

export function fakeClock(){
 let now=0,next=0;const tasks=new Map(),all=new Map();
 return {setTimeout(fn,ms){const id=++next;tasks.set(id,{fn,at:now+ms});all.set(id,fn);return id;},clearTimeout(id){tasks.delete(id);},
  advance(ms){now+=ms;for(const [id,value] of [...tasks])if(value.at<=now){tasks.delete(id);value.fn();}},
  pending:()=>tasks.size,callbacks:()=>[...all.values()],now:()=>now};
}
function harness(revision='r1'){
 const clock=fakeClock(),changes=[];let ids=0;
 const session=createReaderFrameSession({revision,onChange:s=>changes.push(s),setTimer:clock.setTimeout,clearTimer:clock.clearTimeout,newId:()=>`id-${++ids}`,now:clock.now});
 return {session,clock,changes};
}
test('timeout includes a document that never fires load',()=>{
 const {session:s,clock}=harness();s.begin();assert.equal(s.snapshot().phase,'loading');
 clock.advance(READER_FRAME_TIMEOUT_MS-1);assert.equal(s.snapshot().phase,'loading');clock.advance(1);assert.equal(s.snapshot().phase,'timeout');
});
test('source and load are not ready; only the exact acknowledgement completes initialization',()=>{
 const {session:s,clock}=harness();s.begin();const id=s.loaded(s.snapshot().attemptId);
 assert.equal(s.snapshot().phase,'initializing');
 for(const wrong of [{...id,sourceRevision:'other'},{...id,frameAttempt:'old'},{...id,initId:'old'}])assert.equal(s.accept('ready',wrong),false);
 assert.equal(s.accept('ready',id),true);assert.equal(s.snapshot().phase,'ready');assert.equal(clock.pending(),0);
 assert.equal(s.accept('reader-error',id),false);assert.equal(s.accept('ready',id),false);
});
test('an unacknowledged load times out; a current late ready can recover without reloading',()=>{
 const {session:s,clock}=harness();s.begin();const id=s.loaded(s.snapshot().attemptId);
 clock.advance(READER_FRAME_TIMEOUT_MS);assert.equal(s.snapshot().phase,'timeout');assert.equal(s.accept('ready',id),true);assert.equal(s.snapshot().phase,'ready');
});
test('local recovery is single-flight and rejects an old acknowledgement or queued timeout',()=>{
 const {session:s,clock}=harness();s.begin();const old=s.loaded(s.snapshot().attemptId),oldTimer=clock.callbacks().at(-1);
 clock.advance(READER_FRAME_TIMEOUT_MS);assert.equal(s.recover(),true);const current=s.snapshot().attemptId;
 assert.notEqual(current,old.frameAttempt);assert.equal(s.recover(),false);assert.equal(s.loaded(old.frameAttempt),null);assert.equal(s.accept('ready',old),false);
 oldTimer();assert.equal(s.snapshot().phase,'loading');assert.equal(clock.pending(),1);
 const next=s.loaded(current);assert.equal(s.accept('ready',next),true);assert.equal(s.snapshot().phase,'ready');
});
test('load failure and initialization error expose recovery, not success',()=>{
 const {session:s}=harness();s.begin();assert.equal(s.fail('old'),false);assert.equal(s.fail(s.snapshot().attemptId),true);assert.equal(s.snapshot().phase,'error');
 assert.equal(s.recover(),true);const id=s.loaded(s.snapshot().attemptId);assert.equal(s.accept('reader-error',id),true);assert.equal(s.snapshot().phase,'error');
});
test('a new document load invalidates the former load handshake in the same mount',()=>{
 const {session:s}=harness();s.begin();const mount=s.snapshot().attemptId,old=s.loaded(mount),next=s.loaded(mount);
 assert.notEqual(old.initId,next.initId);assert.equal(s.accept('ready',old),false);assert.equal(s.accept('ready',next),true);
});
test('dispose clears pending work and ignores queued callbacks and late messages',()=>{
 const {session:s,clock,changes}=harness();s.begin();const id=s.loaded(s.snapshot().attemptId),count=changes.length;
 s.dispose();for(const callback of clock.callbacks())callback();assert.equal(clock.pending(),0);assert.equal(changes.length,count);
 assert.equal(s.accept('ready',id),false);assert.equal(s.recover(),false);assert.equal(s.loaded(id.frameAttempt),null);
});

test('diagnostics preserve the timed-out stage, not just a generic failure',()=>{
 const {session:s,clock}=harness();s.begin();clock.advance(READER_FRAME_TIMEOUT_MS);
 const loading=s.snapshot();assert.deepEqual(loading.lastError,{event:'timeout',stage:'loading',attemptNo:1,initNo:0,elapsedMs:15000});
 assert.equal(loading.events.at(-1).stage,'loading');assert.equal(loading.presentation,'unknown');
 s.recover();const id=s.loaded(s.snapshot().attemptId);assert.equal(s.sent(id),true);clock.advance(READER_FRAME_TIMEOUT_MS);
 assert.deepEqual(s.snapshot().lastError,{event:'timeout',stage:'initializing',attemptNo:2,initNo:1,elapsedMs:30000});
 assert.equal(s.snapshot().events.at(-1).stage,'initializing');
});

test('load, initialize send and handshake are separate milestones; ACK never claims paint',()=>{
 const {session:s,clock}=harness();s.begin();clock.advance(7);const id=s.loaded(s.snapshot().attemptId);
 clock.advance(3);assert.equal(s.sent(id),true);assert.equal(s.sent(id),false);clock.advance(5);s.accept('ready',id);
 assert.deepEqual(s.snapshot().events.map(({event,elapsedMs})=>[event,elapsedMs]),[['document_loading',0],['document_load',7],['initialize_sent',10],['handshake_ready',15]]);
 assert.equal(s.snapshot().phase,'ready');assert.equal(s.snapshot().presentation,'unknown');assert.equal(s.snapshot().lastError,null);
});

test('recovery retains the last error under its original attempt; stale input cannot append to the new attempt',()=>{
 const {session:s,clock}=harness();s.begin();const old=s.loaded(s.snapshot().attemptId);s.sent(old);const oldTimer=clock.callbacks().at(-1);
 clock.advance(READER_FRAME_TIMEOUT_MS);const error=s.snapshot().lastError;s.recover();const id=s.loaded(s.snapshot().attemptId);s.sent(id);
 const before=s.snapshot();assert.equal(s.sent(old),false);assert.equal(s.accept('reader-error',old),false);assert.equal(s.fail(old.frameAttempt),false);oldTimer();
 assert.deepEqual(s.snapshot(),before);s.accept('ready',id);assert.deepEqual(s.snapshot().lastError,error);
 assert.equal(s.snapshot().attemptNo,2);assert.equal(s.snapshot().initNo,1);assert.equal(s.snapshot().presentation,'unknown');
});

test('diagnostic retention is bounded and payload-free; snapshots cannot mutate retained records',()=>{
 const {session:s}=harness();s.begin();
 for(let n=0;n<10;n++){const id=s.loaded(s.snapshot().attemptId);s.sent({...id,text:'PRIVATE-SOURCE',filename:'PRIVATE-FILE',key:'PRIVATE-KEY'});s.accept('reader-error',{...id,message:'PRIVATE-RESPONSE'});s.recover();}
 const value=s.snapshot();assert.equal(value.events.length,READER_FRAME_TRACE_LIMIT);assert.doesNotMatch(JSON.stringify(value),/PRIVATE-/);
 value.events[0].event='modified';value.lastError.stage='modified';value.events.push({});
 assert.equal(s.snapshot().events.length,READER_FRAME_TRACE_LIMIT);assert.notEqual(s.snapshot().events[0].event,'modified');assert.equal(s.snapshot().lastError.stage,'initializing');
 s.dispose();assert.deepEqual(s.snapshot().events,[]);assert.equal(s.snapshot().lastError,null);
 const fresh=harness('next-source').session;fresh.begin();assert.equal(fresh.snapshot().attemptNo,1);assert.equal(fresh.snapshot().lastError,null);assert.equal(fresh.snapshot().events.length,1);
});

// Exercise the actual component handlers and conditional notice tree. This is
// an offline hook harness, not a claim about browser pixels or load performance.
const componentSource=await readFile(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');
const componentCode=(await transformWithOxc(componentSource.replace(/^import[^\n]*\n/gm,''),'ReaderApp.jsx',{jsx:{runtime:'classic'}})).code.replace('export default','const ReaderApp =');
const sourceValue=revision=>({source:{revision,units:[]},analysis:{batchId:'saved-batch',status:'partial',seq:1,tasks:{}},dispatch:{active:0,waiting:0}});
function componentHarness({withoutAnalysis=false,extraProps={}}={}){
 const clock=fakeClock(),slots=[],effects=[],listeners=new Set(),calls=[],messages=[];let cursor=0,dirty=true,id=0,mounted=true,tree,iframe,element=null,ref=null;
 const holder={value:sourceValue('r1')},imperative={current:null},handled={files:0};
 if(withoutAnalysis)holder.value.analysis=null;
 const useState=initial=>{const index=cursor++;if(!(index in slots))slots[index]=typeof initial==='function'?initial():initial;return [slots[index],value=>{const next=typeof value==='function'?value(slots[index]):value;if(!Object.is(next,slots[index])){slots[index]=next;dirty=true;}}];};
 const useRef=initial=>{const index=cursor++;if(!(index in slots))slots[index]={current:initial};return slots[index];};
 const useMemo=(factory,deps)=>{const index=cursor++,old=slots[index];if(!old||deps.some((v,i)=>!Object.is(v,old.deps[i])))slots[index]={deps,value:factory()};return slots[index].value;};
 const useEffect=(effect,deps)=>{const index=cursor++,old=slots[index];if(!old||deps.some((v,i)=>!Object.is(v,old.deps[i]))){slots[index]={deps,cleanup:old?.cleanup};effects.push(()=>{slots[index].cleanup?.();slots[index].cleanup=effect();});}};
 const fakeWindow={addEventListener(name,fn){if(name==='message')listeners.add(fn);},removeEventListener(name,fn){if(name==='message')listeners.delete(fn);}};
 const React={createElement:(type,attributes,...children)=>({type,props:{...attributes,children}})};
 const deps={readerAssetUrl,React,useState,useRef,useEffect,useMemo,sameReaderSource,l:bilingual,t,useImperativeHandle:(target,factory)=>{target.current=factory();},forwardRef:fn=>fn,
  createReaderFrameSession:options=>createReaderFrameSession({...options,setTimer:clock.setTimeout,clearTimer:clock.clearTimeout,newId:()=>`frame-${++id}`,now:clock.now}),
  readerEvidence:()=>null,segmentEvidence:source=>({sourceRevision:source.revision,sourceId:'u',sentenceId:'s'}),crypto:{randomUUID:()=>`channel-${++id}`},
  location:{origin:'http://127.0.0.1:1420'},window:fakeWindow,setTimeout:clock.setTimeout,clearTimeout:clock.clearTimeout};
 const Component=Function(...Object.keys(deps),componentCode+';return ReaderApp;')(...Object.values(deps));
 const props={job:{id:'synthetic',asr_attempt_id:'attempt',name:'合成',input_source:{kind:'text'}},request:async(path,options)=>{calls.push({path,options});if(withoutAnalysis&&path.endsWith('/ensure'))return {...holder.value,automatic:'disabled'};assert.equal(options?.method??'GET','GET','local recovery must never generate or ensure');assert.ok(path.endsWith('/reader'));return holder.value;},onTools(){},onFiles(){handled.files++;},onSourceRevision(){},onListen(){assert.fail('no video in text fixture');},...extraProps};
 function all(value){if(Array.isArray(value))return value.flatMap(all);if(!value||typeof value!=='object')return [];return [value,...all(value.props?.children)];}
 function text(value){if(Array.isArray(value))return value.map(text).join('');return value&&typeof value==='object'?text(value.props.children):String(value??'');}
 function render(){
  cursor=0;dirty=false;tree=Component(props,imperative);const next=all(tree).find(node=>node.type==='iframe');
  if(next){if(!iframe||iframe.props.key!==next.props.key)element={key:next.props.key,contentWindow:{postMessage(message,origin){messages.push({message,origin,window:this});}}};ref=next.props.ref;ref.current=element;}
  else{if(ref)ref.current=null;element=null;}
  iframe=next;return tree;
 }
 async function settle(){for(let i=0;i<10;i++){render();for(const effect of effects.splice(0))effect();await new Promise(resolve=>setImmediate(resolve));if(!dirty&&!effects.length)break;}return tree;}
 async function emit(data,{window=element?.contentWindow,origin=deps.location.origin}={}){for(const listener of [...listeners])await listener({source:window,origin,data});await settle();}
 async function load(){iframe.props.onLoad({currentTarget:element});await settle();return messages.filter(x=>x.message.action==='initialize-reader').at(-1).message;}
 return {clock,calls,messages,holder,imperative,handled,all,text,settle,emit,load,tree:()=>tree,iframe:()=>iframe,window:()=>element?.contentWindow,
  notices:()=>all(tree).filter(x=>['status','alert'].includes(x.props?.role)),button:label=>all(tree).find(x=>x.type==='button'&&text(x)===label),
  unmount(){mounted=false;for(const slot of slots)slot?.cleanup?.();if(ref)ref.current=null;},isMounted:()=>mounted};
}
test('preferences and settings use the ready reader identity for both directions',async()=>{
 const seen=[];
 const preferences={theme:'dark',themePreference:'system',locale:'en',fontSize:'lg',width:'wide',motion:'reduced'};
 const h=componentHarness({extraProps:{preferences,onOpenSettings:()=>seen.push('settings'),onPreferences:message=>seen.push(message.locale)}});
 await h.settle();const init=await h.load();
 const patch={...init,action:'set-preferences',locale:'zh'};
 await h.emit(patch);
 assert.deepEqual(seen,[]);
 assert.ok(!h.messages.some(({message})=>message.action==='preferences'));
 await h.emit({...init,action:'ready'});
 assert.deepEqual(h.messages.find(({message})=>message.action==='preferences').message,{
  channel:init.channel,action:'preferences',...preferences,frameAttempt:init.frameAttempt,initId:init.initId,sourceRevision:init.sourceRevision,
 });
 await h.emit({...patch,initId:'stale'});
 await h.emit({...init,action:'open-settings'},{window:{}});
 assert.deepEqual(seen,[]);
 await h.emit(patch);await h.emit({...init,action:'open-settings'});
 assert.deepEqual(seen,['zh','settings']);h.unmount();
});
test('actual host retains a rendered loading status after source GET and until exact reader ready',async()=>{
 const h=componentHarness();await h.settle();assert.match(h.notices().map(h.text).join(''),/正在打开阅读页面/);assert.equal(h.tree().props['aria-busy'],true);
 const init=await h.load();assert.match(h.notices().map(h.text).join(''),/正在准备阅读内容/);
 for(const data of [{...init,action:'ready',sourceRevision:'old'},{...init,action:'ready',initId:'old'}])await h.emit(data);
 assert.equal(h.tree().props['aria-busy'],true);await h.emit({...init,action:'ready'});
 assert.equal(h.tree().props['aria-busy'],false);assert.equal(h.notices().length,0);
 assert.equal(h.messages.filter(x=>x.message.action==='state').at(-1).message.analysis.batchId,'saved-batch');h.unmount();
});
test('actual visible timeout recovery remounts only the iframe and makes no new request',async()=>{
 const h=componentHarness();await h.settle();const firstKey=h.iframe().props.key;
 h.clock.advance(READER_FRAME_TIMEOUT_MS);await h.settle();
 const button=h.button('恢复阅读');assert.ok(button);assert.match(h.notices().map(h.text).join(''),/加载超时/);assert.equal(h.notices().find(x=>x.props.role==='alert').props.hidden,undefined);
 const before=h.calls.length;button.props.onClick();button.props.onClick();await h.settle();assert.equal(h.calls.length,before);assert.notEqual(h.iframe().props.key,firstKey);assert.equal(h.button('恢复阅读'),undefined);
 const recoveredKey=h.iframe().props.key;const init=await h.load();assert.equal(h.iframe().props.key,recoveredKey);await h.emit({...init,action:'ready'});
 assert.equal(h.notices().length,0);assert.ok(h.calls.every(x=>!x.options?.method||x.options.method==='GET'));assert.equal(h.messages.findLast(x=>x.message.action==='state').message.analysis.batchId,'saved-batch');h.unmount();
});

test('host exposes collapsed, stage-specific local diagnostics after timeout and retains them after ACK',async()=>{
 const h=componentHarness();await h.settle();h.clock.advance(READER_FRAME_TIMEOUT_MS);await h.settle();
 const detail=()=>h.all(h.tree()).find(x=>x.type==='details');
 assert.ok(detail());assert.equal(detail().props.open,undefined);assert.match(h.text(detail()),/尝试 1/);assert.match(h.text(detail()),/等待阅读页面 load/);
 assert.match(h.text(detail()),/正文实际呈现：未自动验证/);
 const calls=h.calls.length;h.button('恢复阅读').props.onClick();await h.settle();const init=await h.load();await h.emit({...init,action:'ready'});
 assert.equal(h.calls.length,calls);assert.equal(h.notices().length,0);assert.match(h.text(detail()),/本地加载记录 · 尝试 2/);
 assert.match(h.text(detail()),/最近错误：尝试 1 \/ 初始化 0/);assert.match(h.text(detail()),/已发送初始化/);assert.match(h.text(detail()),/收到有效就绪握手/);
 assert.match(h.text(detail()),/正文实际呈现：未自动验证/);h.unmount();
});

test('new source clears the old local diagnostic display instead of relabelling its errors',async()=>{
 const h=componentHarness();await h.settle();const init=await h.load();await h.emit({...init,action:'reader-error',message:'PRIVATE-EXCEPTION'});
 const detail=()=>h.all(h.tree()).find(x=>x.type==='details');assert.ok(detail());assert.match(h.text(detail()),/初始化报告错误/);assert.doesNotMatch(h.text(detail()),/PRIVATE-/);
 h.holder.value=sourceValue('r2');h.clock.advance(1200);await h.settle();assert.equal(detail(),undefined);h.unmount();
});
test('old frame/window/origin/channel cannot acknowledge a recovered frame; queued source location delivers once',async()=>{
 const h=componentHarness();await h.settle();const old=await h.load(),oldWindow=h.window();h.imperative.current.locateSegment('s');
 h.clock.advance(READER_FRAME_TIMEOUT_MS);await h.settle();h.button('恢复阅读').props.onClick();await h.settle();const init=await h.load();
 await h.emit({...old,action:'ready'},{window:oldWindow});await h.emit({...old,action:'ready'});
 await h.emit({...init,action:'ready'},{origin:'https://example.invalid'});await h.emit({...init,channel:'foreign',action:'ready'});
 assert.equal(h.tree().props['aria-busy'],true);assert.equal(h.messages.filter(x=>x.message.action==='locate').length,0);
 await h.emit({...init,action:'ready'});await h.emit({...init,action:'ready'});assert.equal(h.messages.filter(x=>x.message.action==='locate').length,1);h.unmount();
});
test('initialization failure displays a fixed local error and can be locally recovered',async()=>{
 const h=componentHarness();await h.settle();const init=await h.load();await h.emit({...init,action:'reader-error',message:'PRIVATE-EXCEPTION'});
 assert.match(h.notices().map(h.text).join(''),/未能初始化/);assert.doesNotMatch(h.notices().map(h.text).join(''),/PRIVATE-EXCEPTION/);
 h.button('恢复阅读').props.onClick();await h.settle();const next=await h.load();await h.emit({...next,action:'ready'});assert.equal(h.notices().length,0);h.unmount();
});
test('source revision change replaces the frame; stale ready and old queued location do not cross sources',async()=>{
 const h=componentHarness();await h.settle();const old=await h.load();h.imperative.current.locateSegment('s');h.holder.value=sourceValue('r2');
 h.clock.advance(1200);await h.settle();const next=await h.load();assert.equal(next.sourceRevision,'r2');await h.emit({...old,action:'ready'});assert.equal(h.tree().props['aria-busy'],true);
 await h.emit({...next,action:'ready'});assert.equal(h.messages.filter(x=>x.message.action==='locate').length,0);h.unmount();assert.equal(h.clock.pending(),0);
});
test('an old frame action cannot cross the latest-source update before React commits its new frame effect',async()=>{
 const h=componentHarness();await h.settle();const old=await h.load();await h.emit({...old,action:'ready'});
 h.holder.value=sourceValue('r2');h.clock.advance(1200);await new Promise(resolve=>setImmediate(resolve));
 // GET updated latest.current, but deliberately do not render/commit effects yet.
 await h.emit({...old,action:'files'});assert.equal(h.handled.files,0);h.unmount();
});
test('a v1 to v2 layout change reinitializes the frame even at the same source revision',async()=>{
 const h=componentHarness();h.holder.value.source.layout='source-dag-v1';await h.settle();
 const old=await h.load(),oldWindow=h.window(),key=h.iframe().props.key;
 await h.emit({...old,action:'ready'});
 h.holder.value={...sourceValue('r1'),source:{revision:'r1',layout:'source-dag-v2/test',units:[]}};
 h.clock.advance(1200);await h.settle();
 assert.notEqual(h.iframe().props.key,key);
 assert.equal(h.messages.filter(x=>x.message.action==='state'&&x.window===oldWindow).length,1);
 const next=await h.load();assert.equal(next.sourceRevision,old.sourceRevision);
 assert.equal(next.source.layout,'source-dag-v2/test');
 await h.emit({...old,action:'ready'},{window:oldWindow});assert.equal(h.tree().props['aria-busy'],true);
 await h.emit({...next,action:'ready'});assert.equal(h.tree().props['aria-busy'],false);h.unmount();
});
test('local recovery preserves the prior automatic-admission decision even when history has no analysis',async()=>{
 const h=componentHarness({withoutAnalysis:true});await h.settle();assert.equal(h.calls.filter(x=>x.path.endsWith('/ensure')).length,1);
 h.clock.advance(READER_FRAME_TIMEOUT_MS);await h.settle();h.button('恢复阅读').props.onClick();await h.settle();
 const init=await h.load();await h.emit({...init,action:'ready'});assert.equal(h.calls.filter(x=>x.path.endsWith('/ensure')).length,1);
 assert.equal(h.calls.filter(x=>x.path.endsWith('/start')||x.path.endsWith('/cancel')).length,0);h.unmount();
});

const generated=await readFile(new URL('../src/reader/entry.js',import.meta.url),'utf8');
const entryPrefix=generated.slice(0,generated.indexOf('function initialize(')).replace(/^import[^\n]*\n/gm,'');
function entryHarness({fail=false}={}){
 let handler,initializations=0;const sent=[],parent={postMessage:(data,origin)=>sent.push({data,origin})},document={body:{textContent:''}};
 Function('window','parent','location','SQData','document','bilingual','initialize',entryPrefix)({addEventListener:(_name,fn)=>{handler=fn;}},parent,{origin:'http://127.0.0.1:1420'},{readingData:source=>source},document,bilingual,(_data,channel,origin,identity)=>{initializations++;if(fail)throw Error('PRIVATE-ERROR');parent.postMessage({channel,action:'ready',...identity},origin);});
 const data={action:'initialize-reader',channel:'ch',sourceRevision:'r',frameAttempt:'a',initId:'i',source:{revision:'r'}};
 return {data,sent,document,count:()=>initializations,emit:(value=data,options={})=>handler({source:options.source??parent,origin:options.origin??'http://127.0.0.1:1420',data:value})};
}
test('built entry accepts the exact source identity and duplicate handshake acknowledges without reinitializing content',()=>{
 const h=entryHarness();h.emit();h.emit({...h.data,initId:'new-load'});assert.equal(h.count(),1);assert.equal(h.sent.at(-1).data.initId,'new-load');
 h.emit({...h.data,frameAttempt:'other'});h.emit({...h.data,sourceRevision:'other'});assert.equal(h.count(),1);assert.equal(h.sent.length,2);
});
test('built entry rejects wrong window, origin and malformed source identity',()=>{
 const h=entryHarness();h.emit(h.data,{source:{}});h.emit(h.data,{origin:'https://example.invalid'});h.emit({...h.data,sourceRevision:'wrong'});h.emit({...h.data,initId:''});assert.equal(h.count(),0);assert.equal(h.sent.length,0);
});
test('built entry reports a bounded local initialization failure, never the raw exception',()=>{
 const h=entryHarness({fail:true});h.emit();assert.equal(h.sent[0].data.action,'reader-error');assert.equal(h.sent[0].data.initId,'i');assert.doesNotMatch(h.document.body.textContent+JSON.stringify(h.sent),/PRIVATE-ERROR/);
});
