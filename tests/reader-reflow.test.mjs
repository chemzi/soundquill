import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const code=readFileSync(new URL('../src/reader/reading-reflow.js',import.meta.url),'utf8');
function harness(){
 const events={},frames=new Map(),restores=[],rememberArgs=[],document={body:{dataset:{}}};let id=0,captured=123;
 const window={addEventListener:(name,fn)=>(events[name]??=[]).push(fn)};
 const request=fn=>{frames.set(++id,fn);return id;};
 const capture=()=>({unitId:'u',partId:'source:u',offset:captured,screenFraction:.38});
 const control=Function('window','document','$','viewport','scrollDelta','captureContentAnchor','restoreContentAnchor','requestAnimationFrame','cancelAnimationFrame','rememberReadingPosition',`let view='reading',level='full',current='u',busy=false;${code};return {level(value){level=value;},topic(value){current=value;}};`)(window,document,()=>({}),()=>({top:80,height:700}),()=>{},capture,(root,anchor)=>{restores.push(anchor.offset);return {precision:'character',delta:0};},request,at=>frames.delete(at),value=>rememberArgs.push(value));
 return {events,restores,rememberArgs,document,control,setCaptured:value=>captured=value,fire:name=>events[name]?.forEach(fn=>fn()),flush(){while(frames.size){const list=[...frames];frames.clear();list.forEach(([,fn])=>fn());}}};
}
test('responsive reflow uses the prior character anchor, not post-reflow pixels',()=>{
 const h=harness();h.setCaptured(999);h.fire('resize');h.flush();h.fire('resize');h.flush();assert.deepEqual(h.restores,[123,123,123,123]);assert.deepEqual(h.rememberArgs,[true,true]);assert.equal(JSON.parse(h.document.body.dataset.reflowAnchor).precision,'character');
});
test('a user action cancels queued resize compensation',()=>{
 const h=harness();h.fire('resize');h.fire('wheel');h.flush();assert.deepEqual(h.restores,[]);
});
test('fast resize replaces stale callbacks and changed view context cannot be replayed',()=>{
 const h=harness();h.fire('resize');h.fire('resize');h.flush();assert.deepEqual(h.restores,[123,123]);h.restores.length=0;h.fire('resize');h.control.topic('other');h.flush();assert.deepEqual(h.restores,[]);
});
