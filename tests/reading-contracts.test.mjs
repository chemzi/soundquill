import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import ContinuousDocument from '../src/ContinuousDocument.js';
import {buildReadingDocument, unitReadingLayer} from '../src/reading-document.js';
import {createReadingSession, effectiveReadingLevel, readingTransition} from '../src/reading-session.js';
import {sourceTime} from '../src/understanding-model.js';
import {attributionLabel} from '../src/knowledge-model.js';
import AnalysisContent from '../src/AnalysisContent.js';

const source = [{segment_id:'s1', text:'甲原文。乙原文。', start:0}, {segment_id:'s2', text:'完整且未引用的第二段。', start:4}];
const claimA = {claim:'甲归纳', citations:[{segment_id:'s1', quote:'甲原文。'}]};
const claimB = {claim:'乙归纳', citations:[{segment_id:'s1', quote:'乙原文。'}]};
const make = (sourceKey = 'A', revision = 1, points = [claimA]) => buildReadingDocument({sourceKey, revision, sourceState:'complete', segments:source, result:{points}});
const markup = doc => renderToStaticMarkup(React.createElement(ContinuousDocument, {document:doc}));
const partIds = html => [...html.matchAll(/data-reader-part="([^"]+)"/g)].map(match => match[1]);

test('P1: source/revision identity is mandatory, including remember, depth and return', () => {
  const state = createReadingSession('B', 2);
  const navigate = {type:'navigate', kind:'contents', target:{unitId:make('A').units[0].id}};
  assert.equal(readingTransition(state, navigate), state);
  assert.equal(readingTransition(state, {...navigate, sourceKey:'A', revision:2}), state);
  assert.equal(readingTransition(state, {...navigate, sourceKey:'B', revision:1}), state);
  for (const action of [{type:'remember', anchor:{unitId:'old-A'}}, {type:'level', level:'original'},
    {type:'toggle', unitId:'old-A'}, {type:'return'}]) assert.equal(readingTransition(state, action), state);
  const accepted = readingTransition(state, {...navigate, sourceKey:'B', revision:2});
  assert.equal(accepted.history.length, 1);
});

test('P1: corrupt source rows preserve gaps, downgrade completion and expose exact backup', () => {
  const backup = '甲原文。乙原文。\n备份第二段仍在。';
  const doc = buildReadingDocument({sourceKey:'damaged', sourceState:'complete',
    segments:[source[0], {segment_id:'s2', text:42, start:4}], plainText:backup, result:{points:[claimA]}});
  assert.equal(doc.units.length, 2);
  assert.equal(doc.units[0].text, source[0].text);
  assert.equal(doc.units[1].text, null);
  assert.notEqual(doc.sourceState, 'complete');
  assert.equal(doc.units[1].start, null);
  const html = markup(doc);
  assert.ok(html.includes('备份第二段仍在。'));
  assert.ok(html.includes('第 2 段来源文字无法读取'));
  assert.ok(html.includes('完整性未确认'));
  assert.ok(!html.includes('当前来源已保存；'));
  assert.equal(unitReadingLayer(doc, doc.units[1].id, 'original').available, false);
});

test('P2: reordered claims retain DOM part identity, not their former array index', () => {
  const before = make('A', 1, [claimA, claimB]), after = make('A', 2, [claimB, claimA]);
  assert.equal(before.claims[0].id, after.claims[1].id);
  assert.equal(partIds(markup(before))[0], partIds(markup(after))[1]);
  assert.notEqual(partIds(markup(before))[0], partIds(markup(after))[0]);
});

// Executes the actual component with a deterministic hook/commit harness and
// mocked DOM/controller. This is NOT React browser, ResizeObserver or GUI proof.
function componentHarness(initial) {
  const slots = [], effects = [], calls = {captures:0, settles:0, restores:0, listens:[], scrolls:0};
  let cursor = 0, dirty = false, doc = initial;
  const ref = {current:null};
  const changed = (a, b) => !a || !b || a.length !== b.length || a.some((v, i) => !Object.is(v, b[i]));
  const useRef = value => {const at = cursor++; return slots[at] ??= {current:value};};
  const useMemo = (fn, deps) => {const at = cursor++; if (!slots[at] || changed(slots[at].deps, deps)) slots[at] = {deps, value:fn()}; return slots[at].value;};
  const useLayoutEffect = (effect, deps) => {const at = cursor++; if (!slots[at] || changed(slots[at].deps, deps)) {
    const old = slots[at]; slots[at] = {deps}; effects.push(() => {old?.cleanup?.(); slots[at].cleanup = effect();});
  }};
  const useReducer = (reduce, arg, init) => {
    const at = cursor++; if (!slots[at]) slots[at] = {state:init(arg)};
    return [slots[at].state, action => {const next = reduce(slots[at].state, action); dirty ||= next !== slots[at].state; slots[at].state = next;}];
  };
  const root = {ownerDocument:{defaultView:{innerHeight:800, scrollBy() {calls.scrolls++;}}, activeElement:null}, contains:() => false,
    querySelectorAll:() => doc.units.map(unit => ({dataset:{readerUnit:unit.id}, scrollIntoView() {calls.scrolls++;}, focus() {}}))};
  const createAnchorController = () => ({capture() {calls.captures++; return {unitId:doc.units[0].id};},
    settle() {calls.settles++;}, restore() {calls.restores++;}, dispose() {}});
  const dependencies = {React, forwardRef:fn => fn, useRef, useMemo, useReducer, useId:() => 'contract',
    useEffect:useLayoutEffect, useLayoutEffect, useImperativeHandle:(ref, factory, deps) => useLayoutEffect(() => {ref.current = factory();}, deps),
    AnalysisContent, unitReadingLayer, createReadingSession, effectiveReadingLevel, readingTransition,
    createAnchorController, sourceTime, attributionLabel};
  const code = readFileSync(new URL('../src/ContinuousDocument.js', import.meta.url), 'utf8').replace(/^import[^\n]*\n/gm, '').replace('export default ', 'const Component = ');
  const Component = Function(...Object.keys(dependencies), code + '; return Component;')(...Object.values(dependencies));
  function render(next = doc) {
    doc = next;
    do {
      dirty = false; cursor = 0;
      const tree = Component({document:doc, onListen:unit => calls.listens.push(unit.id)}, ref);
      tree.props.ref.current = root;
      while (effects.length) effects.shift()();
    } while (dirty);
  }
  render(); return {render, ref, calls, unmount() {for (const slot of slots) slot?.cleanup?.();}};
}

test('P1: retained A callbacks cannot write pending/history or trigger B side effects, including A-B-A', () => {
  const a = make('A'), b = make('B'), harness = componentHarness(a), old = harness.ref.current;
  harness.render(b);
  const before = structuredClone(harness.calls), state = harness.ref.current.getState();
  assert.equal(old.navigate('listen', {unitId:a.units[0].id}), false);
  assert.equal(old.returnToReading(), false);
  harness.render();
  assert.deepEqual(harness.calls, before);
  assert.deepEqual(harness.ref.current.getState(), state);
  assert.equal(harness.ref.current.navigate('listen', {unitId:b.units[0].id}), true);
  harness.render();
  assert.deepEqual(harness.calls.listens, [b.units[0].id]);
  harness.render(a);
  assert.equal(old.navigate('listen', {unitId:a.units[0].id}), false);
  harness.unmount();
  assert.equal(harness.ref.current.navigate('listen', {unitId:a.units[0].id}), false);
});

test('revision commit explicitly settles with unchanged root size and cancels pending old-revision effects', () => {
  const before = make('A', 1, [claimA, claimB]), after = make('A', 2, [claimB, claimA]);
  const harness = componentHarness(before), old = harness.ref.current;
  const settled = harness.calls.settles;
  assert.equal(old.navigate('listen', {unitId:before.units[0].id}), true);
  harness.render(after); // queued navigation has not committed before revision changes
  assert.ok(harness.calls.settles > settled, 'no observer notification is emitted by this harness');
  assert.deepEqual(harness.calls.listens, []);
  assert.equal(old.navigate('listen', {unitId:before.units[0].id}), false);
  assert.equal(harness.ref.current.getState().revision, 2);
  harness.unmount();
});
