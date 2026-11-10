import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const main=await readFile(new URL('../src/main.jsx',import.meta.url),'utf8');
test('new analysis clears selection only and never saves settings or starts requests',()=>{
 const body=/function newAnalysis\(\)\{([^}]+)\}/.exec(main)[1],calls=[];
 const names=['setSourceFile','invalidateView','setJob','setFile','setExperimentalCuts','setImportKind','setPanel','setError'];
 const invoke=(active,busy)=>Function('active','busy','selectionEpoch',...names,body)(active,busy,{current:0},...names.map(n=>(...args)=>calls.push([n,...args])));
 invoke(true,false);invoke(false,true);assert.equal(calls.length,0);invoke(false,false);
 assert.deepEqual(calls,[['setSourceFile',null],['invalidateView'],['setJob',null],['setFile',null],['setExperimentalCuts',false],['setImportKind','media'],['setPanel',null],['setError','']]);
 assert.match(main,/onNewAnalysis=\{newAnalysis\}/);
});
test('file and new actions use existing host identity validation and separate navigation styling',async()=>{
 const host=await readFile(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');
 const bridge=await readFile(new URL('../src/reader/production-bridge.js',import.meta.url),'utf8');
 const guard=host.indexOf("frameSession.current.matches(event.data)"),action=host.indexOf("action==='new-analysis'");assert.ok(guard>=0&&action>=0&&guard<action);
 assert.match(bridge,/files.textContent='← 返回文件列表'/);assert.match(bridge,/sendHost\('new-analysis'\)/);
 assert.match(bridge,/querySelector\('\.bar \.brand'\).after\(files\)/);
});
test('unified selection routes text without starting work and ignores a stale view',async()=>{
 const body=/async function choose\(next\)\{([\s\S]*?)\r?\n \}\r?\n async function chooseFromDisk/.exec(main)[1];
 const names=['setError','invalidateView','setSubtitleChoice','setExperimentalCuts','setJob','setFile','setSourceFile','setImportKind'];
 const epoch={current:0},view={current:0},calls=[];let release;
 const classifySelectedFile=()=>new Promise(r=>release=r);
 const invoke=Function('active','busy','selectionEpoch','viewEpoch','classifySelectedFile',...names,'return async function(next){'+body+'}')(false,false,epoch,view,classifySelectedFile,...names.map(n=>(...args)=>calls.push([n,...args])));
 const file={name:'source.txt'},pending=invoke(file);release({kind:'text',file});await pending;
 assert.ok(calls.some(c=>c[0]==='setSourceFile'&&c[1]===file));assert.ok(calls.some(c=>c[0]==='setImportKind'&&c[1]==='text'));
 calls.length=0;const stale=invoke(file);view.current++;release({kind:'media',file});await stale;
 assert.deepEqual(calls,[['setError','']]);
});

test('imported subtitle default export keeps original cue times',()=>{
 const expression=/const reading=(.*?),approximate=/.exec(main)[1];
 const reading=Function('original','textSource','ext','readingLayout','return '+expression);
 for(const ext of ['srt','vtt'])assert.equal(reading(false,true,ext,{status:'ready',approximate:true}),false);
 assert.equal(reading(false,false,'srt',{status:'ready'}),true);
});
