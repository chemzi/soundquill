import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const main=await readFile(new URL('../src/main.jsx',import.meta.url),'utf8');
test('new analysis clears selection only and never saves settings or starts requests',()=>{
 const body=/function newAnalysis\(\)\{([^}]+)\}/.exec(main)[1],calls=[];
 const names=['setSourceFile','invalidateView','setJob','setFile','setExperimentalCuts','setPanel','setError','setPasteOpen','setPastedText','setPasteReset','setFileNotice','setSaveStatus'];
 const invoke=(active,busy)=>Function('active','busy','selectionEpoch','intakeLock','requestAnimationFrame',...names,body)(active,busy,{current:0},{current:false},()=>{},...names.map(n=>(...args)=>calls.push([n,...args])));
 invoke(true,false);invoke(false,true);assert.equal(calls.length,0);invoke(false,false);
 assert.deepEqual(calls.map(([name])=>name),names);assert.equal(calls.find(([name])=>name==='setPasteReset')[1](1),2);
 assert.match(main,/onNewAnalysis=\{newAnalysis\}/);
});
test('file and new actions use existing host identity validation and separate navigation styling',async()=>{
 const host=await readFile(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');
 const bridge=await readFile(new URL('../src/reader/production-bridge.js',import.meta.url),'utf8');
 const html=await readFile(new URL('../src/reader/reader.html',import.meta.url),'utf8');
 const guard=host.indexOf("frameSession.current.matches(event.data)"),action=host.indexOf("action==='new-analysis'");assert.ok(guard>=0&&action>=0&&guard<action);
 assert.match(bridge,/\$\('host-new-analysis'\).onclick=\(\)=>sendHost\('new-analysis'\)/);
 assert.match(bridge,/\$\('host-files'\).onclick=\(\)=>sendHost\('files'\)/);
 assert.match(html,/<div class="bar-left">\s*<button[^>]+id="host-files"/);
});
test('unified selection routes text without starting work and ignores a stale view',async()=>{
 const body=/async function choose\(next\)\{([\s\S]*?)\r?\n \}\r?\n async function chooseFromDisk/.exec(main)[1];
 const names=['setError','invalidateView','setSubtitleChoice','setExperimentalCuts','setJob','setFile','setSourceFile','setPastedText','setPasteOpen'];
 const epoch={current:0},view={current:0},calls=[];let release;
 const classifySelectedFile=()=>new Promise(r=>release=r);
 const invoke=Function('active','busy','intakeLock','selectionEpoch','viewEpoch','classifySelectedFile',...names,'return async function(next){'+body+'}')(false,false,{current:false},epoch,view,classifySelectedFile,...names.map(n=>(...args)=>calls.push([n,...args])));
 const file={name:'source.txt'},pending=invoke(file);release({kind:'text',file});await pending;
 assert.ok(calls.some(c=>c[0]==='setSourceFile'&&c[1]===file));assert.ok(calls.some(c=>c[0]==='setPasteOpen'&&c[1]===true));
 calls.length=0;const stale=invoke(file);view.current++;release({kind:'media',file});await stale;
 assert.deepEqual(calls,[['setError','']]);
});

test('text and media intake have the same synchronous lock before React can render busy',()=>{
 const body=/function beginIntake\(\)\{([^}]+)\}/.exec(main)[1];
 const states=[],lock={current:false};
 const begin=()=>Function('active','intakeLock','setBusy',body)(false,lock,busy=>states.push(busy));
 assert.equal(begin(),true);
 assert.equal(begin(),false);
 assert.deepEqual(states,[true]);
 assert.match(main,/async function start\(\)\{if\(!file\|\|!beginIntake\(\)\)return/);
 assert.match(main,/beginIntake=\{beginIntake\} finishIntake=\{finishIntake\}/);
});

test('imported subtitle default export keeps original cue times',()=>{
 const expression=/const reading=(.*?),approximate=/.exec(main)[1];
 const reading=Function('original','textSource','ext','readingLayout','return '+expression);
 for(const ext of ['srt','vtt'])assert.equal(reading(false,true,ext,{status:'ready',approximate:true}),false);
 assert.equal(reading(false,false,'srt',{status:'ready'}),true);
});
