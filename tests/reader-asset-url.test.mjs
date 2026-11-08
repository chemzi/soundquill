import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {readerAssetUrl} from '../src/reader-asset-url.js';
test('reader HTML cache identity changes only with valid build identity',()=>{const a='a'.repeat(40),b='b'.repeat(40);assert.equal(readerAssetUrl(a),'./reader.html?build='+a);assert.notEqual(readerAssetUrl(a),readerAssetUrl(b));assert.equal(readerAssetUrl(a.toUpperCase()),readerAssetUrl(a));for(const v of [null,undefined,'',{},'https://elsewhere.test',a+'#x'])assert.equal(readerAssetUrl(v),'./reader.html');});
test('actual host supplies health build identity to iframe asset URL',async()=>{const main=await readFile(new URL('../src/main.jsx',import.meta.url),'utf8'),host=await readFile(new URL('../src/ReaderApp.jsx',import.meta.url),'utf8');assert.match(main,/<ReaderApp buildCommit=\{health\?\.build_commit\}/);assert.match(host,/src=\{readerAssetUrl\(buildCommit\)\}/);});
