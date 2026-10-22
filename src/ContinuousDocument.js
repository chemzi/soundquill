import React, {forwardRef, useEffect, useId, useImperativeHandle, useLayoutEffect, useReducer, useRef} from 'react';
import AnalysisContent from './AnalysisContent.js';
import {unitReadingLayer} from './reading-document.js';
import {createReadingSession, effectiveReadingLevel, readingTransition} from './reading-session.js';
import {createAnchorController} from './content-anchor.js';
import {sourceTime} from './understanding-model.js';
import {attributionLabel} from './knowledge-model.js';
const h = React.createElement;

// Shared semantic reading surface, staged for integration after layout review.
// No page chrome, provider settings, inference client or result persistence here.
export default forwardRef(function ContinuousDocument({document, onListen, resolveFocus, viewportTop = 0}, ref) {
  const root = useRef(null), controller = useRef(null), pending = useRef(null), prefix = useId();
  const [state, dispatch] = useReducer(readingTransition, document.sourceKey, createReadingSession);
  useLayoutEffect(() => {dispatch({type:'source', sourceKey:document.sourceKey});}, [document.sourceKey]);
  useEffect(() => {
    const window = root.current.ownerDocument.defaultView;
    controller.current = createAnchorController({root:root.current, scrollTarget:window,
      viewport:() => ({top:viewportTop, height:window.innerHeight - viewportTop}),
      scrollBy:delta => window.scrollBy({top:delta, behavior:'instant'})});
    return () => {controller.current.dispose(); controller.current = null;};
  }, [document.sourceKey, viewportTop]);
  const unitElement = id => Array.from(root.current.querySelectorAll('[data-reader-unit]')).find(el => el.dataset.readerUnit === id);
  function remember(unitId, returnFocus) {
    const anchor = controller.current?.capture(unitId);
    const active = root.current.ownerDocument.activeElement;
    const focus = typeof returnFocus === 'string' ? returnFocus : root.current.contains(active) ? active.dataset.readerFocus ?? null : null;
    dispatch({type:'remember', anchor, focus});
  }
  function change(action, unitId) {
    remember(unitId); pending.current = 'depth'; dispatch(action);
  }
  function navigate(kind, target, {returnFocus} = {}) {
    const unit = document.unitById.get(target.unitId);
    if (!unit || kind === 'listen' && (unit.start === null || typeof onListen !== 'function')) return false;
    remember(null, returnFocus); pending.current = 'navigate';
    dispatch({type:'navigate', kind, target:{unitId:unit.id, ...(kind === 'listen' ? {start:unit.start} : {})}});
    return true;
  }
  function returnToReading() {
    if (!state.history.length) return false;
    pending.current = 'return'; dispatch({type:'return'}); return true;
  }
  useImperativeHandle(ref, () => ({navigate, returnToReading, getState:() => state}), [state, document, onListen, resolveFocus]);
  useLayoutEffect(() => {
    const operation = pending.current; pending.current = null;
    if (!operation) return;
    if (operation === 'navigate') {
      if (state.destination.kind === 'listen') onListen(document.unitById.get(state.destination.unitId));
      else {
        const unit = unitElement(state.destination.unitId);
        unit?.scrollIntoView({block:'center', behavior:'instant'});
        unit?.focus({preventScroll:true}); controller.current?.capture(state.destination.unitId);
      }
    } else {
      controller.current?.restore(state.anchor);
      if (operation === 'return' && state.focus) {
        const focus = Array.from(root.current.querySelectorAll('[data-reader-focus]')).find(el => el.dataset.readerFocus === state.focus) ?? resolveFocus?.(state.focus);
        focus?.focus({preventScroll:true});
      }
    }
  }, [state]);
  const unplaced = document.unplacedClaimIds.map(id => document.claimById.get(id));
  return h('section', {ref:root, className:'continuous-document', 'aria-label':'连续来源阅读', style:{overflowAnchor:'none'}},
    h('div', {role:'group', 'aria-label':'已保存阅读层级'},
      ...[['summary','归纳与字幕'], ['original','来源原文']].map(([level, label]) => h('button', {
        key:level, type:'button', 'data-reader-focus':`level:${level}`, 'aria-pressed':state.level === level,
        onClick:() => change({type:'level', level})}, label)),
      state.history.length > 0 && h('button', {type:'button', onClick:returnToReading}, '返回阅读位置')),
    h('p', {role:'status'}, document.sourceState === 'complete' ? '当前来源已保存；不代表 AI 分析已完成。' :
      document.sourceState === 'partial' ? '当前已保存来源 · 尚未覆盖全部视频。' : '来源完整性待核。'),
    ...document.units.map((unit, index) => {
      const level = effectiveReadingLevel(state, unit.id), layer = unitReadingLayer(document, unit.id, level);
      const bodyId = `${prefix}-source-${index}`, local = Object.hasOwn(state.localLevels, unit.id);
      return h('section', {key:unit.id, className:'continuous-unit', 'data-reader-unit':unit.id, tabIndex:-1,
        'data-reader-focus':`unit:${unit.id}`, 'aria-label':`来源第 ${index + 1} 段`},
        h('header', null, h('small', null, `来源 ${index + 1}`),
          Number.isFinite(unit.start) && typeof onListen === 'function' && h('button', {type:'button',
            'data-reader-focus':`listen:${unit.id}`, onClick:() => navigate('listen', {unitId:unit.id})}, `${sourceTime(unit.start)} 回听`)),
        layer.actual === 'original'
          ? h('p', {id:bodyId, 'data-reader-part':'original', style:{whiteSpace:'pre-wrap'}}, layer.text)
          : h('div', {id:bodyId}, ...layer.claims.map(claim => h('div', {key:claim.id},
            h('small', null, claim.unitIds.length > 1 ? `已保存归纳 · 关联 ${claim.unitIds.length} 个来源段` : '已保存归纳'),
            claim.attribution !== 'unspecified' && h('small', null, ` · ${attributionLabel(claim.attribution)}`),
            claim.mapping === 'partial' && h('small', null, ' · 部分引用尚未关联当前来源'),
            h('div', {'data-reader-part':`claim:${claim.index}`}, h(AnalysisContent, {text:claim.text}))))),
        !layer.available && h('small', {role:'status'}, '此段未保存独立归纳，显示完整字幕。'),
        state.level !== 'original' && (layer.available || local) && h('button', {type:'button',
          'aria-expanded':local, 'aria-controls':bodyId, 'data-reader-focus':`expand:${unit.id}`,
          onClick:() => change({type:'toggle', unitId:unit.id}, unit.id)}, local ? '收回完整字幕' : '原位展开完整字幕'),
        layer.references.length > 0 && h('small', null, '此段也支持前文归纳；完整来源仍保留。'));
    }),
    !document.units.length && h('p', {role:'status'}, '此记录尚无可用的完整来源正文。'),
    unplaced.length > 0 && h('section', {'aria-label':'尚未关联到当前来源的归纳'},
      h('h3', null, '尚未关联到当前来源的归纳'),
      h('p', null, '保留已有内容，不把它当作当前字幕段的缩写。'),
      ...unplaced.map(claim => h(AnalysisContent, {key:claim.id, text:claim.text}))),
    document.uncertainty && h('section', {'aria-label':'待核对与限制'}, h('h3', null, '待核对与限制'),
      h(AnalysisContent, {text:document.uncertainty})));
});
