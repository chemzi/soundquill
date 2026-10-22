import React, {forwardRef, useId, useImperativeHandle, useLayoutEffect, useMemo, useReducer, useRef} from 'react';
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
  const scope = useMemo(() => ({sourceKey:document.sourceKey, revision:document.revision}), [document.sourceKey, document.revision]);
  const activeScope = useRef(null);
  const [state, dispatch] = useReducer(readingTransition, document, value => createReadingSession(value.sourceKey, value.revision));
  useLayoutEffect(() => {
    activeScope.current = scope; pending.current = null;
    dispatch({type:'source', ...scope});
  }, [scope]);
  useLayoutEffect(() => () => {activeScope.current = null; pending.current = null;}, []);
  useLayoutEffect(() => {
    const window = root.current.ownerDocument.defaultView;
    controller.current = {sourceKey:scope.sourceKey, ...createAnchorController({root:root.current, scrollTarget:window,
      viewport:() => ({top:viewportTop, height:window.innerHeight - viewportTop}),
      scrollBy:delta => window.scrollBy({top:delta, behavior:'instant'})})};
    return () => {controller.current.dispose(); controller.current = null;};
  }, [document.sourceKey, viewportTop]);
  // Same-height reorder/content replacement may never notify ResizeObserver.
  // Settle the previous character anchor explicitly after each revision commit.
  useLayoutEffect(() => {if (controller.current?.sourceKey === scope.sourceKey) controller.current.settle();}, [scope]);
  const isActive = () => activeScope.current === scope && state.sourceKey === scope.sourceKey &&
    Object.is(state.revision, scope.revision) && controller.current?.sourceKey === scope.sourceKey;
  const send = action => dispatch({...action, ...scope});
  const unitElement = id => Array.from(root.current.querySelectorAll('[data-reader-unit]')).find(el => el.dataset.readerUnit === id);
  function remember(unitId, returnFocus) {
    const anchor = controller.current?.capture(unitId);
    const active = root.current.ownerDocument.activeElement;
    const focus = typeof returnFocus === 'string' ? returnFocus : root.current.contains(active) ? active.dataset.readerFocus ?? null : null;
    send({type:'remember', anchor, focus});
  }
  function change(action, unitId) {
    if (!isActive()) return false;
    remember(unitId); pending.current = {kind:'depth', scope}; send(action); return true;
  }
  function navigate(kind, target, {returnFocus} = {}) {
    if (!isActive() || !['contents','question-source','cross-reference','listen'].includes(kind)) return false;
    const unit = document.unitById.get(target?.unitId);
    if (!unit || kind === 'listen' && (unit.start === null || typeof onListen !== 'function')) return false;
    remember(null, returnFocus); pending.current = {kind:'navigate', scope};
    send({type:'navigate', kind, target:{unitId:unit.id, ...(kind === 'listen' ? {start:unit.start} : {})}});
    return true;
  }
  function returnToReading() {
    if (!isActive() || !state.history.length) return false;
    pending.current = {kind:'return', scope}; send({type:'return'}); return true;
  }
  useImperativeHandle(ref, () => ({navigate, returnToReading, getState:() => state}), [state, document, onListen, resolveFocus, scope]);
  useLayoutEffect(() => {
    const operation = pending.current; pending.current = null;
    if (!operation || operation.scope !== scope || !isActive()) return;
    if (operation.kind === 'navigate') {
      if (!state.destination || !document.unitById.has(state.destination.unitId)) return;
      if (state.destination.kind === 'listen') onListen(document.unitById.get(state.destination.unitId));
      else {
        const unit = unitElement(state.destination.unitId);
        unit?.scrollIntoView({block:'center', behavior:'instant'});
        unit?.focus({preventScroll:true}); controller.current?.capture(state.destination.unitId);
      }
    } else {
      controller.current?.restore(state.anchor);
      if (operation.kind === 'return' && state.focus) {
        const focus = Array.from(root.current.querySelectorAll('[data-reader-focus]')).find(el => el.dataset.readerFocus === state.focus) ?? resolveFocus?.(state.focus);
        focus?.focus({preventScroll:true});
      }
    }
  }, [state, scope]);
  const unplaced = document.unplacedClaimIds.map(id => document.claimById.get(id));
  return h('section', {ref:root, className:'continuous-document', 'aria-label':'连续来源阅读', style:{overflowAnchor:'none'}},
    h('div', {role:'group', 'aria-label':'已保存阅读层级'},
      ...[['summary','归纳与字幕'], ['original','来源原文']].map(([level, label]) => h('button', {
        key:level, type:'button', 'data-reader-focus':`level:${level}`, 'aria-pressed':state.level === level,
        onClick:() => change({type:'level', level})}, label)),
      state.history.length > 0 && h('button', {type:'button', onClick:returnToReading}, '返回阅读位置')),
    h('p', {role:'status'}, document.sourceIntegrity === 'degraded' ? '来源存在无法读取的部分，完整性未确认。' : document.sourceState === 'complete' ? '当前来源已保存；不代表 AI 分析已完成。' :
      document.sourceState === 'partial' ? '当前已保存来源 · 尚未覆盖全部视频。' : '来源完整性待核。'),
    document.issues.length > 0 && h('details', null, h('summary', null, `来源读取提示（${document.issues.length}）`),
      ...document.issues.map((issue, index) => h('p', {key:index}, issue.code === 'invalid_source_text' ? `第 ${issue.index + 1} 段来源文字无法读取。` :
        issue.code === 'invalid_source_segments' ? '来源段列表格式异常。' : issue.code === 'source_id_duplicate' ? '存在重复来源标识，相关定位不可用。' : '部分来源缺少标识，保留文字但无法定位。'))),
    document.recoveryText && h('details', null, h('summary', null, '查看保存的纯文本备份（未分段核对）'),
      h('p', null, '此备份未关联时间或补入缺失段落，请重新读取保存来源核对。'), h('pre', {style:{whiteSpace:'pre-wrap'}}, document.recoveryText)),
    ...document.units.map((unit, index) => {
      const level = effectiveReadingLevel(state, unit.id), layer = unitReadingLayer(document, unit.id, level);
      const bodyId = `${prefix}-source-${index}`, local = Object.hasOwn(state.localLevels, unit.id);
      return h('section', {key:unit.id, className:'continuous-unit', 'data-reader-unit':unit.id, tabIndex:-1,
        'data-reader-focus':`unit:${unit.id}`, 'aria-label':`来源第 ${index + 1} 段`},
        h('header', null, h('small', null, `来源 ${index + 1}`),
          Number.isFinite(unit.start) && typeof onListen === 'function' && h('button', {type:'button',
            'data-reader-focus':`listen:${unit.id}`, onClick:() => navigate('listen', {unitId:unit.id})}, `${sourceTime(unit.start)} 回听`)),
        unit.text === null ? h('p', {id:bodyId, role:'alert'}, `第 ${unit.index + 1} 段来源文字无法读取。请重新读取该任务的保存来源；此处不会补写文字。`) : layer.actual === 'original'
          ? h('p', {id:bodyId, 'data-reader-part':'original', style:{whiteSpace:'pre-wrap'}}, layer.text)
          : h('div', {id:bodyId}, ...layer.claims.map(claim => h('div', {key:claim.id},
            h('small', null, claim.unitIds.length > 1 ? `已保存归纳 · 关联 ${claim.unitIds.length} 个来源段` : '已保存归纳'),
            claim.attribution !== 'unspecified' && h('small', null, ` · ${attributionLabel(claim.attribution)}`),
            claim.mapping === 'partial' && h('small', null, ' · 部分引用尚未关联当前来源'),
            h('div', {'data-reader-part':`claim:${encodeURIComponent(claim.id)}`}, h(AnalysisContent, {text:claim.text}))))),
        !layer.available && unit.text !== null && h('small', {role:'status'}, '此段未保存独立归纳，显示完整字幕。'),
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
