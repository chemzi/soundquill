import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const runtime=await readFile(new URL('../src/reader/reader-runtime.js',import.meta.url),'utf8');
const css=await readFile(new URL('../src/reader/reader_v2.css',import.meta.url),'utf8');
const tokens=await readFile(new URL('../src/design-tokens.css',import.meta.url),'utf8');
const build=await readFile(new URL('../scripts/build-reader.mjs',import.meta.url),'utf8');
test('both Opus layouts render complete escaped claim titles and a single leaf action',()=>{
 const map=runtime.split('function renderMap(){')[1].split('function preserve(')[0];
 for(const structure of ['class="tree"','class="tree-root"','class="tree-branches"','class="branch"','class="node topic"','class="leaves"','class="leaf"','class="node claim"','class="map-cards"','class="map-card"']){
  assert.ok(map.includes(structure),structure);
 }
 assert.match(map,/t\.claims\.map/);
 assert.match(map,/esc\(c.title\)/);
 assert.match(map,/data-node=/);
 assert.doesNotMatch(map,/slice\(|substring\(|data-map-quote|map-sub|map-claims/);
 assert.match(css,/\.node \.label\s*\{[^}]*overflow-wrap:\s*anywhere/);
 assert.match(css,/\.tree \.node\.claim::before/);
});
test('six tint values, horizontal tree and responsive card grid retain keyboard focus',()=>{
 assert.match(build,/import '.\/reader_v2.css'/);
 for(let i=1;i<=6;i++)assert.ok(tokens.includes(`--tint-${i}:`));
 assert.match(runtime,/i%6\+1/);
 assert.match(tokens,/:focus-visible/);
 assert.match(css,/#map-tree\s*\{[^}]*overflow:\s*auto/);
 assert.match(css,/\.map-cards\s*\{[^}]*grid-template-columns:\s*repeat\(auto-fill/);
});
