import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const main=await readFile(new URL('../src/main.jsx',import.meta.url),'utf8');
test('new analysis clears selection only and never saves settings or starts requests',()=>{
 const body=/function newAnalysis\(\)\{([^}]+)\}/.exec(main)[1],calls=[];
 const names=['invalidateView','setJob','setFile','setExperimentalCuts','setImportKind','setPanel','setError'];
 const invoke=(active,busy)=>Function('active','busy',...names,body)(active,busy,...names.map(n=>(...args)=>calls.push([n,...args])));
 invoke(true,false);invoke(false,true);assert.equal(calls.length,0);invoke(false,false);
 assert.deepEqual(calls,[['invalidateView'],['setJob',null],['setFile',null],['setExperimentalCuts',false],['setImportKind','media'],['setPanel',null],['setError','']]);
 assert.match(main,/onNewAnalysis=\{newAnalysis\}/);
});
test('file and new actions use existing host identity validation and separate navigation styling',async()=>{
 const host=await readFile(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');
 const bridge=await readFile(new URL('../src/reader/production-bridge.js',import.meta.url),'utf8');
 const guard=host.indexOf("frameSession.current.matches(event.data)"),action=host.indexOf("action==='new-analysis'");assert.ok(guard>=0&&action>=0&&guard<action);
 assert.match(bridge,/files.textContent='← 返回文件列表'/);assert.match(bridge,/sendHost\('new-analysis'\)/);
 assert.match(bridge,/querySelector\('\.bar \.brand'\).after\(files\)/);
});
