// Independent implementation inspired by TextFold's content + viewport anchor.
// DOM contract: unit[data-reader-unit], text[data-reader-part]. Parts contain only
// reading text, not controls. Explicit viewport metrics permit page or panel use.
const clamp = value => Math.max(0, Math.min(1, value));
const distance = (rect, y) => y < rect.top ? rect.top - y : y > rect.bottom ? y - rect.bottom : 0;
const elements = (root, selector) => Array.from(root.querySelectorAll(selector)).filter(el => el.getClientRects().length);
function nearest(elements, y) {
  return elements.map(el => ({el, rect:el.getBoundingClientRect()})).sort((a, b) => distance(a.rect, y) - distance(b.rect, y))[0];
}
function textNodes(part) {
  const walker = part.ownerDocument.createTreeWalker(part, 4), nodes = [];
  let node, start = 0;
  while ((node = walker.nextNode())) {
    nodes.push({node, start}); start += node.length;
  }
  return nodes;
}
function characterRect(document, node, offset) {
  if (!node.length) return null;
  const range = document.createRange();
  range.setStart(node, Math.min(offset, node.length - 1));
  range.setEnd(node, Math.min(offset + 1, node.length));
  return Array.from(range.getClientRects()).find(rect => rect.height > 0) ?? null;
}
function offsetAtLine(part, y) {
  let best = null;
  for (const {node, start} of textNodes(part)) {
    // Horizontal text has monotonic line y. Binary search avoids one range per
    // character when the reader is midway through a very long paragraph.
    let lo = 0, hi = node.length - 1;
    while (lo <= hi) {
      const at = (lo + hi) >>> 1, rect = characterRect(part.ownerDocument, node, at);
      if (!rect) break;
      const delta = distance(rect, y);
      if (!best || delta < best.delta || delta === best.delta && start + at < best.offset)
        best = {offset:start + at, rect, delta};
      if (rect.bottom >= y) hi = at - 1; else lo = at + 1;
    }
  }
  return best;
}
function rectAtOffset(part, offset) {
  const nodes = textNodes(part);
  const entry = nodes.find(({node, start}) => offset >= start && offset < start + node.length);
  return entry ? characterRect(part.ownerDocument, entry.node, offset - entry.start) : null;
}

export function captureContentAnchor(root, viewport, unitId = null) {
  if (!root || viewport.height <= 0) return null;
  const y = viewport.top + viewport.height * .38;
  const units = elements(root, '[data-reader-unit]');
  const current = unitId ? nearest(units.filter(el => el.dataset.readerUnit === unitId), y) : nearest(units, y);
  if (!current) return null;
  const {el:unit, rect} = current;
  const part = nearest(elements(unit, '[data-reader-part]'), y)?.el;
  const character = part && offsetAtLine(part, y);
  // Reflow within the same representation uses a UTF-16 offset (DOM Range
  // indexing), never a fraction of a title or a saved scrollTop.
  const contentY = character?.rect.top ?? Math.max(rect.top, Math.min(y, rect.bottom));
  return {unitId:unit.dataset.readerUnit, partId:part?.dataset.readerPart ?? null,
    text:character ? part.textContent : null, offset:character?.offset ?? null,
    fraction:clamp((contentY - rect.top) / Math.max(1, rect.height)),
    screenFraction:clamp((contentY - viewport.top) / viewport.height)};
}

export function measureContentAnchor(root, anchor, viewport) {
  if (!root || !anchor || viewport.height <= 0) return null;
  const unit = elements(root, '[data-reader-unit]').find(el => el.dataset.readerUnit === anchor.unitId);
  if (!unit) return null; // never silently restore to a different source
  const part = elements(unit, '[data-reader-part]').find(el => el.dataset.readerPart === anchor.partId);
  const sameText = part && part.textContent === anchor.text && Number.isInteger(anchor.offset);
  const glyph = sameText ? rectAtOffset(part, anchor.offset) : null;
  const rect = unit.getBoundingClientRect();
  const contentY = glyph?.top ?? rect.top + clamp(anchor.fraction) * rect.height;
  return {delta:contentY - (viewport.top + clamp(anchor.screenFraction) * viewport.height),
    precision:glyph ? 'character' : 'unit', unitId:anchor.unitId};
}

export function restoreContentAnchor(root, anchor, viewport, scrollBy) {
  const measured = measureContentAnchor(root, anchor, viewport);
  if (measured && Math.abs(measured.delta) > .5) scrollBy(measured.delta);
  return measured;
}

// Call before a React commit or another deliberate mutation, then settle after
// layout. ResizeObserver uses the previous anchor so asynchronous content above
// the reader is compensated. User scrolling replaces it rather than snapping back.
export function createAnchorController({root, viewport, scrollBy, scrollTarget, resizeObserver = globalThis.ResizeObserver}) {
  let anchor = null, disposed = false, frame = null, restoring = false;
  const window = root.ownerDocument.defaultView;
  const capture = unitId => (anchor = captureContentAnchor(root, viewport(), unitId));
  const settle = () => {
    if (disposed) return null;
    restoring = true;
    const result = restoreContentAnchor(root, anchor, viewport(), scrollBy);
    // Keep the saved text position through multiple layout passes. Native scroll
    // events caused by compensation must not recapture a different reading line.
    if (frame !== null) window.cancelAnimationFrame(frame);
    frame = window.requestAnimationFrame(() => {restoring = false; frame = null;});
    return result;
  };
  const onScroll = () => {if (!restoring) capture();};
  const onUserInput = () => {restoring = false;};
  scrollTarget.addEventListener('scroll', onScroll, {passive:true});
  scrollTarget.addEventListener('wheel', onUserInput, {passive:true});
  scrollTarget.addEventListener('touchstart', onUserInput, {passive:true});
  scrollTarget.addEventListener('keydown', onUserInput);
  window.addEventListener('resize', settle);
  const observer = resizeObserver ? new resizeObserver(() => {if (anchor) settle();}) : null;
  observer?.observe(root);
  capture();
  return {capture, settle, restore(value) {anchor = value; return settle();},
    dispose() {
      disposed = true; observer?.disconnect();
      if (frame !== null) window.cancelAnimationFrame(frame);
      scrollTarget.removeEventListener('scroll', onScroll);
      scrollTarget.removeEventListener('wheel', onUserInput);
      scrollTarget.removeEventListener('touchstart', onUserInput);
      scrollTarget.removeEventListener('keydown', onUserInput);
      window.removeEventListener('resize', settle);
    }};
}
