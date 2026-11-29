import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {transformWithOxc} from 'vite';
import {bilingual,t} from '../src/i18n/index.js';

const source=await readFile(new URL('../src/TrialEngineSetup.jsx',import.meta.url),'utf8');
const compiled=(await transformWithOxc(source.replace(/^import[^\n]+\n/gm,''),'TrialEngineSetup.jsx',{jsx:{runtime:'classic'}})).code;
function harness(next,{postError=false,postDeferred=null}={}){
 const state=[];let cursor=0,checks=0,requests=0;
 const React={createElement:(type,props,...children)=>({type,props:{...props,children}})};
 const useState=initial=>{const index=cursor++;if(!(index in state))state[index]=initial;return [state[index],value=>{state[index]=typeof value==='function'?value(state[index]):value;}];};
 const Component=Function('React','useState','b','t',compiled.replace('export default function','function')+';return TrialEngineSetup;')(React,useState,bilingual,t);
 const props={health:{ready:false},request:async()=>{requests++;if(postError)throw Error('Nano 模型目录不存在');return postDeferred?postDeferred.promise:{note:'路径已保存。'};},onConfigured:async()=>{checks++;return next;}};
 const render=()=>{cursor=0;return Component(props);};
 function all(value){if(Array.isArray(value))return value.flatMap(all);if(!value||typeof value!=='object')return [];return [value,...all(value.props?.children)];}
 let tree=render();for(let index=0;index<3;index++){all(tree).filter(node=>node.type==='input')[index].props.onChange({target:{value:'/synthetic/'+index}});tree=render();}
 return {render,all,checks:()=>checks,requests:()=>requests,save:async()=>{const button=all(render()).find(node=>node.type==='button');assert.equal(button.props.disabled,false);await button.props.onClick();return render();}};
}
const message=(h,tree)=>h.all(tree).find(node=>node.props?.role==='status')?.props.children.join('');

test('real setup component distinguishes POST success from failed engine detection',async()=>{
 const h=harness({ready:false,service_ready:true,error:'synthetic detection failed'});const tree=await h.save();
 assert.match(message(h,tree),/但配置检测未通过：synthetic detection failed/);assert.doesNotMatch(message(h,tree),/配置检测已通过/);assert.equal(h.checks(),1);
});
test('real setup component reports actual ready result and preserves input failure',async()=>{
 const h=harness({ready:true});assert.match(message(h,await h.save()),/配置检测已通过.*尚未执行识别/);
 const bad=harness({ready:true},{postError:true});assert.match(message(bad,await bad.save()),/Nano 模型目录不存在/);assert.equal(bad.checks(),0);
 const superseded=harness({ready:false,superseded:true});assert.match(message(superseded,await superseded.save()),/等待最新检测结果/);
});

test('explicit collapse restores summary focus and keeps edited paths without saving or detecting',()=>{
 const h=harness({ready:true}),before=h.all(h.render()).filter(node=>node.type==='input').map(node=>node.props.value);
 let focused=0;const panel={open:true,querySelector:selector=>{assert.equal(selector,'summary');return {focus:()=>focused++};}};
 const button=h.all(h.render()).find(node=>node.props?.className==='text-action mature-engine-close');
 assert.equal(button.props.type,'button');button.props.onClick({currentTarget:{closest:()=>panel}});
 assert.equal(panel.open,false);assert.equal(focused,1);assert.equal(h.requests(),0);assert.equal(h.checks(),0);
 assert.deepEqual(h.all(h.render()).filter(node=>node.type==='input').map(node=>node.props.value),before);
});

test('collapse stays available during a pending save without duplicating or cancelling detection',async()=>{
 const pending=deferred(),h=harness({ready:true},{postDeferred:pending}),save=h.save();
 const tree=h.render(),button=h.all(tree).find(node=>node.props?.className==='text-action mature-engine-close');
 assert.ok(h.all(tree).filter(node=>node.type==='input').every(node=>node.props.disabled));assert.equal(button.props.disabled,undefined);
 let focused=false;const panel={open:true,querySelector:()=>({focus:()=>{focused=true;}})};
 button.props.onClick({currentTarget:{closest:()=>panel}});assert.equal(panel.open,false);assert.equal(focused,true);
 assert.equal(h.requests(),1);assert.equal(h.checks(),0);pending.resolve({note:'路径已保存。'});
 const complete=await save;assert.equal(h.requests(),1);assert.equal(h.checks(),1);assert.match(message(h,complete),/配置检测已通过/);
});

const app=await readFile(new URL('../src/main.jsx',import.meta.url),'utf8');
const start=app.indexOf(' async function recheckEngine()');
const body=app.slice(start,app.indexOf('\n useEffect(',start));
function deferred(){let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no;});return {promise,resolve,reject};}
function checker(readHealth,request){
 const healthEpoch={current:0},health=[],checking=[],errors=[],history=[];
 const dependencies={healthEpoch,readHealth,request,isTauri:()=>false,invoke:()=>{throw Error('no native invoke');},setChecking:value=>checking.push(value),setError:value=>errors.push(value),setHealth:value=>health.push(value),setHistory:value=>history.push(value)};
 const names=Object.keys(dependencies);
 const recheck=Function(...names,'let sessionPromise,desktopInstance;'+body+';return recheckEngine;')(...names.map(name=>dependencies[name]));
 return {...dependencies,health,checking,errors,history,recheck};
}
test('actual recheck returns health despite history failure and ignores late old failure/finally',async()=>{
 const first=deferred(),second=deferred();let calls=0;
 const c=checker(()=>++calls===1?first.promise:second.promise,async()=>{throw Error('synthetic history failure');});
 const old=c.recheck(),fresh=c.recheck();second.resolve({ready:true,service_ready:true});
 assert.equal((await fresh).ready,true);assert.equal(c.health.at(-1).ready,true);assert.match(c.errors.at(-1),/历史列表读取失败/);
 const count=c.health.length;first.reject(Error('stale failure'));assert.equal((await old).superseded,true);
 assert.equal(c.health.length,count);assert.deepEqual(c.checking,[true,true,false]);
});
test('actual initial health callback cannot overwrite a newer detection',async()=>{
 const initial=deferred(),fresh=deferred();
 const c=checker(()=>fresh.promise,async()=>[]);
 const statement=app.match(/useEffect\(\(\)=>\{const epoch=healthEpoch\.current;[^\n]+\},\[\]\);/)[0];
 const callback=statement.replace(/^useEffect\(/,'').replace(/,\[\]\);$/,'');
 const names=['healthEpoch','request','setHealth','setHistory','isTauri','setError'];
 const effect=Function(...names,'return '+callback)(c.healthEpoch,path=>path==='/api/health'?initial.promise:Promise.resolve([]),c.setHealth,c.setHistory,c.isTauri,c.setError);
 effect();const current=c.recheck();fresh.resolve({ready:false,error:'current missing engine'});await current;
 initial.resolve({ready:true});await new Promise(resolve=>setImmediate(resolve));
 assert.equal(c.health.length,1);assert.equal(c.health[0].ready,false);
});
