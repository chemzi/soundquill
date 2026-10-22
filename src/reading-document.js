// A local projection of saved sources/results. No fetch, generation or storage.
// sourceKey identifies a source edition (job + ASR attempt), NOT a stream revision.
import {pointAttribution} from './knowledge-model.js';
const text = value => typeof value === 'string' ? value : '';
const validId = value => typeof value === 'string' && value.trim() ? value : null;
const time = value => Number.isFinite(value) && value >= 0 ? value : null;
const key = (...parts) => JSON.stringify(parts);

// Only an exact, unique quote in its designated source is mapped. This is a
// conservative reading association, not a replacement for backend validation.
function quoteRange(source, quote) {
  if (typeof source !== 'string' || !quote) return null;
  const start = source.indexOf(quote);
  return start < 0 || source.indexOf(quote, start + 1) >= 0 ? null : {start, end:start + quote.length};
}

export function buildReadingDocument({sourceKey, revision = null, sourceState = 'unknown', segments = [], plainText = '', result, coverage = null}) {
  if (!validId(sourceKey)) throw new TypeError('A stable source edition key is required');
  const issues = [], occurrences = new Map(), bySegment = new Map();
  const sources = Array.isArray(segments) ? [...segments] : [];
  if (!Array.isArray(segments)) issues.push({code:'invalid_source_segments'});
  const units = sources.flatMap((segment, index) => {
    const readable = typeof segment?.text === 'string';
    if (!readable) issues.push({code:'invalid_source_text', index});
    const segmentId = validId(segment?.segment_id);
    // Missing IDs retain text and a deterministic local identity, but cannot be
    // cited or played. Include full content in fallback identity: no hash collision.
    const basis = key(segmentId ? 'segment' : readable ? 'unidentified' : 'unreadable', segmentId ?? (readable ? segment.text : index));
    const occurrence = occurrences.get(basis) ?? 0;
    occurrences.set(basis, occurrence + 1);
    const id = key(sourceKey, basis, occurrence);
    const unit = {id, segmentId, index, text:readable ? segment.text : null, start:readable && segmentId ? time(segment.start) : null,
      end:readable && segmentId ? time(segment.end) : null, claimIds:[], referenceClaimIds:[], identity:!readable ? 'unavailable' : segmentId ? 'source' : 'content'};
    if (segmentId) {
      const rows = bySegment.get(segmentId) ?? []; rows.push(unit); bySegment.set(segmentId, rows);
    } else issues.push({code:'source_id_missing', unitId:id});
    return [unit];
  });
  const degraded = issues.some(issue => ['invalid_source_text','invalid_source_segments'].includes(issue.code));
  if (!degraded && !units.length && text(plainText)) units.push({id:key(sourceKey, 'plain'), segmentId:null, index:0,
    text:plainText, start:null, end:null, claimIds:[], referenceClaimIds:[], identity:'plain'});
  for (const [segmentId, rows] of bySegment) if (rows.length > 1) {
    issues.push({code:'source_id_duplicate', segmentId});
    for (const row of rows) {row.start = null; row.end = null; row.identity = 'ambiguous';}
  }
  const unitById = new Map(units.map(unit => [unit.id, unit]));
  const claimOccurrences = new Map();
  const claims = (Array.isArray(result?.points) ? result.points : []).flatMap((point, index) => {
    if (!text(point?.claim).trim()) return [];
    const citations = (Array.isArray(point.citations) ? point.citations : []).map((citation, citationIndex) => {
      const explicit = citation && Object.hasOwn(citation, 'source_locator');
      const segmentId = validId((explicit ? citation.source_locator : citation)?.segment_id);
      const rows = bySegment.get(segmentId) ?? [];
      const quote = text(citation?.quote);
      const range = rows.length === 1 ? quoteRange(rows[0].text, quote) : null;
      const status = !segmentId ? 'missing_locator' : !rows.length ? 'missing_source' : rows.length > 1 ? 'ambiguous_source' : rows[0].text === null ? 'unreadable_source' : !range ? 'quote_unresolved' : 'mapped';
      return {index:citationIndex, segmentId, quote, status, unitId:range ? rows[0].id : null, range};
    });
    const basis = key(point.claim, citations.map(c => [c.segmentId, c.quote]));
    const occurrence = claimOccurrences.get(basis) ?? 0; claimOccurrences.set(basis, occurrence + 1);
    const id = key(sourceKey, 'claim', basis, occurrence);
    const unitIds = [...new Set(citations.filter(c => c.unitId).map(c => c.unitId))];
    const related = unitIds.map(id => unitById.get(id)).sort((a, b) => a.index - b.index);
    const owner = related[0];
    // A multi-source claim is shown once, with all associations intact. It must
    // never masquerade as an independently generated summary of each source row.
    if (owner) owner.claimIds.push(id);
    related.slice(1).forEach(unit => unit.referenceClaimIds.push(id));
    return [{id, index, text:point.claim, attribution:pointAttribution(point.attribution), citations, unitIds:related.map(unit => unit.id), ownerUnitId:owner?.id ?? null,
      mapping:citations.length && citations.every(c => c.status === 'mapped') ? 'complete' : related.length ? 'partial' : 'unmapped'}];
  });
  return {sourceKey, revision, sourceState:!degraded && units.length && ['complete','partial'].includes(sourceState) ? sourceState : 'unknown', units, claims, coverage, issues,
    sourceIntegrity:degraded ? 'degraded' : 'readable', recoveryText:degraded ? text(plainText) : '',
    unitById, claimById:new Map(claims.map(claim => [claim.id, claim])),
    savedResult:result ?? null, uncertainty:text(result?.uncertainty),
    unplacedClaimIds:claims.filter(claim => !claim.ownerUnitId).map(claim => claim.id)};
}

export const readingLevels = Object.freeze(['outline', 'summary', 'original']);
export function unitReadingLayer(document, unitId, level) {
  if (!readingLevels.includes(level)) throw new TypeError('Unknown reading level');
  const unit = document.unitById.get(unitId);
  if (!unit) return null;
  const claims = unit.claimIds.map(id => document.claimById.get(id));
  const references = unit.referenceClaimIds.map(id => document.claimById.get(id));
  // Existing SoundQuill caches do not contain a per-source outline. Do not
  // truncate a claim and pretend that it is a generated outline.
  const readable = typeof unit.text === 'string';
  const available = readable && (level === 'original' || level === 'summary' && claims.length > 0);
  const actual = available ? level : 'original';
  return {unitId, requested:level, actual, available, origin:actual === 'original' ? 'source' : 'saved-analysis',
    text:actual === 'original' ? unit.text : null, claims:actual === 'summary' ? claims : [], references,
    missingReason:!readable ? 'source_text_unavailable' : available ? null : level === 'outline' ? 'outline_not_saved' : 'unit_summary_not_saved'};
}
