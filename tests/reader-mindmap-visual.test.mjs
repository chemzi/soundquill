import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const runtime=await readFile(new URL('../src/reader/reader-runtime.js',import.meta.url),'utf8');
const css=await readFile(new URL('../src/reader/reader_v2.css',import.meta.url),'utf8');
const tokens=await readFile(new URL('../src/design-tokens.css',import.meta.url),'utf8');
const build=await readFile(new URL('../scripts/build-reader.mjs',import.meta.url),'utf8');
test('mindmap keeps complete escaped titles and all source actions, no clipping or truncation',()=>{
 const map=runtime.split("$('map-tree').innerHTML=")[1].split('\n')[0];
 assert.match(map,/t\.claims\.map/);assert.match(map,/esc\(c.title\)/);assert.match(map,/data-map-quote/);assert.doesNotMatch(map,/slice\(|substring\(/);
 assert.match(map,/map-topic-index/);assert.match(map,/t.claims.length/);assert.match(map,/data-tone/);
 const titles=css.match(/\.map-(?:sub > summary b|claim > \.node)\s*\{[^}]+\}/g);
 assert.equal(titles?.length,2);
 for(const rule of titles){assert.match(rule,/overflow-wrap:\s*anywhere/);assert.doesNotMatch(rule,/line-clamp|text-overflow|overflow:\s*hidden/);}
});
test('six theme palettes, readable spacing, mobile stacking and keyboard focus are present in actual entry',()=>{
 assert.match(build,/import '.\/reader_v2.css'/);
 for(let i=0;i<6;i++)assert.ok(css.includes(`[data-tone="${i}"]`));
 assert.match(css,/white-space:\s*normal/);assert.match(tokens,/:focus-visible/);
 assert.match(css,/@media \(max-width: 860px\)/);
 assert.match(css,/overflow-wrap: anywhere/);
});
