import {readingLevels} from './reading-document.js';
const copy = value => value == null ? value : structuredClone(value);
const navigationKinds = new Set(['contents', 'question-source', 'cross-reference', 'listen']);
const snapshot = state => copy({sourceKey:state.sourceKey, level:state.level, localLevels:state.localLevels,
  anchor:state.anchor, positions:state.positions, focus:state.focus, selection:state.selection});

export function createReadingSession(sourceKey, revision = null) {
  if (typeof sourceKey !== 'string' || !sourceKey) throw new TypeError('Source edition required');
  return {sourceKey, revision, level:'summary', localLevels:{}, positions:{}, anchor:null, focus:null, selection:null, history:[], destination:null};
}
export function effectiveReadingLevel(state, unitId) {return state.localLevels[unitId] ?? state.level;}
function savedPosition(state) {
  const unitId = state.anchor?.unitId;
  return state.positions[unitId]?.[effectiveReadingLevel(state, unitId)] ?? state.anchor;
}

// One state machine for all explicit navigation. Local expansion/global depth
// never push a navigation entry and never receive a request/generation callback.
export function readingTransition(state, action) {
  // Only the component's committed-document effect may dispatch this lifecycle action.
  if (action.type === 'source') {
    const revision = action.revision ?? null;
    return action.sourceKey !== state.sourceKey ? createReadingSession(action.sourceKey, revision) :
      Object.is(revision, state.revision) ? state : {...state, revision, destination:null};
  }
  if (action.sourceKey !== state.sourceKey || !Object.hasOwn(action, 'revision') || !Object.is(action.revision, state.revision)) return state;
  if (action.type === 'remember') {
    const anchor = copy(action.anchor), unitId = anchor?.unitId;
    const positions = unitId ? {...state.positions, [unitId]:{...state.positions[unitId], [effectiveReadingLevel(state, unitId)]:anchor}} : state.positions;
    return {...state, positions, anchor, focus:copy(action.focus ?? null)};
  }
  if (action.type === 'level') {
    if (!readingLevels.includes(action.level)) throw new TypeError('Unknown reading level');
    const next = {...state, level:action.level}; // explicit local overrides survive global changes
    return {...next, anchor:savedPosition(next)};
  }
  if (action.type === 'toggle') {
    if (typeof action.unitId !== 'string' || !action.unitId) throw new TypeError('Unit required');
    const localLevels = {...state.localLevels};
    if (Object.hasOwn(localLevels, action.unitId)) delete localLevels[action.unitId];
    else if (state.level !== 'original') localLevels[action.unitId] = 'original';
    const next = {...state, localLevels};
    return {...next, anchor:savedPosition(next)};
  }
  if (action.type === 'navigate') {
    if (!navigationKinds.has(action.kind) || !action.target?.unitId) throw new TypeError('Explicit source navigation required');
    if (action.kind === 'listen' && (!Number.isFinite(action.target.start) || action.target.start < 0)) return state;
    return {...state, history:[...state.history, snapshot(state)].slice(-64),
      destination:{...copy(action.target), kind:action.kind}, selection:action.target.unitId};
  }
  if (action.type === 'return') {
    const previous = state.history.at(-1);
    return previous ? {...state, ...copy(previous), history:state.history.slice(0, -1), destination:null} : state;
  }
  throw new TypeError('Unknown reading action');
}
