import test from 'node:test';
import assert from 'node:assert/strict';
import {buildReadingDocument, unitReadingLayer} from '../src/reading-document.js';
import {createReadingSession, effectiveReadingLevel, readingTransition as transition} from '../src/reading-session.js';
import {captureContentAnchor, measureContentAnchor} from '../src/content-anchor.js';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import ContinuousDocument from '../src/ContinuousDocument.js';
// Valid UI actions always carry the current document binding. Unbound/stale
// counterexamples call the reducer directly in reading-contracts.test.mjs.
const readingTransition = (state, action) => transition(state, {sourceKey:state.sourceKey, revision:state.revision, ...action});

const segments = Array.from({length:30}, (_, index) => ({segment_id:`s${index + 1}`, start:index * 10,
  end:(index + 1) * 10, text:`第${index + 1}段。完整字幕保留开头、论证、例子和结尾；摘要引用只截取其中一句。\n没有引用到的句子仍然属于这一段。`}));
const point = {claim:'保存的跨段归纳。', citations:[{segment_id:'s8', quote:'完整字幕保留开头、论证、例子和结尾'},
  {segment_id:'s20', quote:'没有引用到的句子仍然属于这一段。'}]};
const input = {sourceKey:'synthetic:attempt-1', segments, result:{points:[point]}, coverage:{mode:'source-prefix'}};
const doc = buildReadingDocument(input);

test('30 full source units remain in order; original means entire source, not quotation', () => {
  const before = structuredClone(input);
  for (const level of ['outline','summary','original']) {
    assert.equal(doc.units.length, 30);
    const layers = doc.units.map(unit => unitReadingLayer(doc, unit.id, level));
    assert.equal(layers[7].unitId, doc.units[7].id);
    assert.equal(layers[19].unitId, doc.units[19].id);
    if (level === 'original') assert.deepEqual(layers.map(layer => layer.text), segments.map(s => s.text));
  }
  assert.equal(unitReadingLayer(doc, doc.units[7].id, 'outline').available, false);
  assert.equal(unitReadingLayer(doc, doc.units[0].id, 'summary').text, segments[0].text);
  assert.equal(doc.coverage.mode, 'source-prefix');
  assert.deepEqual(input, before);
});

test('cross-source claim is owned once and retains both source relationships', () => {
  assert.equal(doc.claims.length, 1);
  assert.deepEqual(doc.claims[0].unitIds, [doc.units[7].id, doc.units[19].id]);
  assert.equal(doc.units.flatMap(u => u.claimIds).length, 1);
  assert.deepEqual(doc.units[19].referenceClaimIds, [doc.claims[0].id]);
  assert.equal(unitReadingLayer(doc, doc.units[19].id, 'summary').actual, 'original');
});

test('append/reorder preserves canonical IDs; a new source edition resets identity', () => {
  const changed = buildReadingDocument({...input, revision:'later', segments:[{segment_id:'extra', text:'插入的完整文字。'}, ...segments]});
  assert.equal(changed.units[8].id, doc.units[7].id);
  assert.equal(changed.claims[0].id, doc.claims[0].id);
  assert.notEqual(buildReadingDocument({...input, sourceKey:'synthetic:attempt-2'}).units[7].id, doc.units[7].id);
});

test('missing, duplicate, stale and repeated-quote sources cannot acquire false mappings or times', () => {
  const bad = buildReadingDocument({sourceKey:'bad', segments:[{segment_id:'same', text:'相同。', start:5},
    {segment_id:'same', text:'另一个。', start:6}, {segment_id:'repeat', text:'重复重复'}, {text:'没有ID也保留全部。', start:100}],
    result:{points:[{claim:'未核对归纳', citations:[{segment_id:'same', quote:'相同。'}, {segment_id:'absent', quote:'无'},
      {segment_id:'repeat', quote:'重复'}, {segment_id:'same', quote:'相同。', source_locator:null},
      {segment_id:'repeat', quote:'旧版本文字'}]}]}});
  assert.equal(bad.units.length, 4);
  assert.ok(bad.units.every(u => u.start === null));
  assert.deepEqual(bad.claims[0].unitIds, []);
  assert.equal(bad.unplacedClaimIds.length, 1);
  assert.deepEqual(bad.claims[0].citations.map(c => c.status), ['ambiguous_source','missing_source','quote_unresolved','missing_locator','quote_unresolved']);
});

test('plain text and empty source are explicit; no fabricated original from AI text', () => {
  const plain = buildReadingDocument({sourceKey:'plain', plainText:'整段文字\n所有原始换行', result:{points:[point]}});
  assert.equal(plain.units[0].text, '整段文字\n所有原始换行');
  assert.equal(plain.units[0].start, null);
  assert.equal(plain.unplacedClaimIds.length, 1);
  assert.equal(buildReadingDocument({sourceKey:'empty', result:{points:[point]}}).units.length, 0);
});

test('semantic component renders all 30 source units, full uncited text and accessible expansion without network inputs', () => {
  const html = renderToStaticMarkup(React.createElement(ContinuousDocument, {document:doc}));
  assert.equal((html.match(/class="continuous-unit"/g) ?? []).length, 30);
  assert.equal((html.match(/保存的跨段归纳。/g) ?? []).length, 1);
  assert.ok(html.includes('第30段。完整字幕保留开头、论证、例子和结尾'));
  assert.match(html, /aria-expanded="false" aria-controls="[^"]+"/);
  assert.equal((html.match(/原位展开完整字幕/g) ?? []).length, 1);
});

test('local depth toggles do not navigate or affect neighbors; shared return restores all reading state', () => {
  let state = createReadingSession(doc.sourceKey);
  const unitId = doc.units[7].id;
  state = readingTransition(state, {type:'toggle', unitId});
  assert.equal(effectiveReadingLevel(state, unitId), 'original');
  assert.equal(effectiveReadingLevel(state, doc.units[8].id), 'summary');
  const anchor = {unitId, partId:'source', offset:28, text:segments[7].text, screenFraction:.38, fraction:.5};
  state = readingTransition(state, {type:'remember', anchor, focus:{unitId, control:'expand'}});
  const start = structuredClone(state);
  for (const [kind, target] of [['contents',{unitId:doc.units[19].id}], ['question-source',{unitId:doc.units[1].id}],
    ['listen',{unitId:doc.units[1].id, start:10}]]) state = readingTransition(state, {type:'navigate', kind, target});
  state = readingTransition(state, {type:'level', level:'original'});
  assert.equal(state.history.length, 3);
  for (let n = 0; n < 3; n++) state = readingTransition(state, {type:'return'});
  assert.deepEqual(state, start);
  state = readingTransition(state, {type:'toggle', unitId});
  assert.equal(effectiveReadingLevel(state, unitId), 'summary');
  assert.equal(state.history.length, 0);
  assert.deepEqual(readingTransition(start, {type:'navigate', kind:'listen', target:{unitId}}), start);
  assert.equal(readingTransition(start, {type:'source', sourceKey:'other'}).history.length, 0);
  assert.deepEqual(readingTransition(start, {type:'toggle', unitId, sourceKey:'other'}), start);
});

test('ten local expand/collapse cycles and global round-trip retain distinct content positions', () => {
  const unitId = doc.units[7].id;
  let state = createReadingSession(doc.sourceKey);
  const summary = {unitId, partId:'summary', text:'短归纳', offset:2};
  const original = {unitId, partId:'original', text:segments[7].text, offset:45};
  for (let count = 0; count < 10; count++) {
    state = readingTransition(state, {type:'remember', anchor:summary});
    state = readingTransition(state, {type:'toggle', unitId});
    if (count) assert.equal(state.anchor.offset, 45);
    state = readingTransition(state, {type:'remember', anchor:original});
    state = readingTransition(state, {type:'toggle', unitId});
    assert.deepEqual(state.anchor, summary);
    assert.equal(effectiveReadingLevel(state, doc.units[19].id), 'summary');
  }
  state = readingTransition(state, {type:'level', level:'original'});
  assert.deepEqual(state.anchor, original);
  state = readingTransition(state, {type:'level', level:'summary'});
  assert.deepEqual(state.anchor, summary);
  assert.equal(state.history.length, 0);
});

// A deterministic geometry model is NOT a browser/physical interaction test.
// It simulates real wrapping of a long text node to verify character identity.
function geometry() {
  let top = -400, width = 20, content = '甲乙丙丁'.repeat(400);
  const node = {get length() {return content.length;}};
  const rect = offset => ({top:top + Math.floor(offset / width) * 24, bottom:top + (Math.floor(offset / width) + 1) * 24, height:24});
  const ownerDocument = {createTreeWalker:() => {let done = false; return {nextNode() {if (done) return null; done = true; return node;}};},
    createRange:() => {let at = 0; return {setStart:(_, offset) => {at = offset;}, setEnd() {}, getClientRects:() => [rect(at)]};}};
  const part = {ownerDocument, dataset:{readerPart:'original'}, get textContent() {return content;},
    getClientRects:() => [part.getBoundingClientRect()], getBoundingClientRect:() => ({top, bottom:top + Math.ceil(content.length / width) * 24, height:Math.ceil(content.length / width) * 24})};
  const unit = {...part, dataset:{readerUnit:'unit-8'}, querySelectorAll:() => [part]};
  const root = {querySelectorAll:() => [unit]};
  return {root, change(values) {top = values.top ?? top; width = values.width ?? width; content = values.content ?? content;}, rect};
}
test('long-paragraph offset survives narrower wrapping and inserted content; absent text reports only unit precision', () => {
  const g = geometry(), viewport = {top:58, height:740};
  const anchor = captureContentAnchor(g.root, viewport);
  assert.ok(anchor.offset > 500, 'anchor must be in the middle, not the title');
  const originalY = g.rect(anchor.offset).top;
  g.change({width:11, top:230});
  const restored = measureContentAnchor(g.root, anchor, viewport);
  assert.equal(restored.precision, 'character');
  assert.ok(Math.abs(g.rect(anchor.offset).top - restored.delta - originalY) < .001);
  g.change({content:'保存的短摘要。'});
  assert.equal(measureContentAnchor(g.root, anchor, viewport).precision, 'unit');
  assert.equal(measureContentAnchor(g.root, {...anchor, unitId:'deleted'}, viewport), null);
});
