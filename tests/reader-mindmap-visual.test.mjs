import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const runtime=await readFile(new URL('../src/reader/reader-runtime.js',import.meta.url),'utf8');
const css=await readFile(new URL('../src/reader/mindmap.css',import.meta.url),'utf8');
const build=await readFile(new URL('../scripts/build-reader.mjs',import.meta.url),'utf8');
test('mindmap keeps complete escaped titles and all source actions, no clipping or truncation',()=>{
 const map=runtime.split("$('map-tree').innerHTML=")[1].split('\n')[0];
 assert.match(map,/t\.claims\.map/);assert.match(map,/esc\(c.title\)/);assert.match(map,/data-map-quote/);assert.doesNotMatch(map,/slice\(|substring\(/);
 assert.match(map,/map-topic-index/);assert.match(map,/t.claims.length/);assert.match(map,/data-tone/);
 assert.doesNotMatch(css,/line-clamp|text-overflow|overflow:\s*hidden/);
});
test('six theme palettes, readable spacing, mobile stacking and keyboard focus are present in actual entry',()=>{
 assert.match(build,/import '.\/mindmap.css'/);
 for(let i=1;i<6;i++)assert.ok(css.includes(`[data-tone="${i}"]`));
 assert.match(css,/gap:12px!important/);assert.match(css,/white-space:normal/);assert.match(css,/focus-visible/);
 assert.match(css,/@media\(max-width:900px\)/);assert.match(css,/@media\(max-width:650px\)/);
});
