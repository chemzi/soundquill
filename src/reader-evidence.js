// Resolve only current local source identities. Never locate repeated text by search.
export function readerEvidence(source,sourceId,sentenceId,endSentenceId){
 const unit=source?.units?.find(u=>u.id===sourceId);
 if(endSentenceId!==undefined&&!sentenceId)return null;
 const sentence=sentenceId?unit?.sentences.find(s=>s.id===sentenceId):unit?.sentences[0];
 if(!sentence)return null;
 const endSentence=endSentenceId===undefined?sentence:unit.sentences.find(s=>s.id===endSentenceId);
 const valid=s=>s&&Number.isFinite(s.timeStart)&&Number.isFinite(s.timeEnd)&&s.timeStart>=0&&s.timeEnd>=s.timeStart;
 const timed=valid(sentence)&&valid(endSentence)&&endSentence.timeStart>=sentence.timeStart&&endSentence.timeEnd>=sentence.timeEnd;
 if(endSentenceId!==undefined&&!timed)return null;
 return {sourceRevision:source.revision,sourceId:unit.id,sentenceId:sentence.id,segmentId:sentence.segmentId,
  start:timed?sentence.timeStart:null,end:timed?endSentence.timeEnd:null,precision:endSentence!==sentence?'source-range':'original-segment'};
}
export function segmentEvidence(source,segmentId,startChar){
 const matches = sentence => {
  if (sentence.segmentId !== segmentId) return false;
  if (startChar === undefined) return true;
  const [start,end] = sentence.id.slice(segmentId.length + 1).split(':').map(Number);
  return start <= startChar && startChar < end;
 };
 const unit=source?.units?.find(u=>u.sentences.some(matches));
 const sentence=unit?.sentences.find(matches);
 return sentence?readerEvidence(source,unit.id,sentence.id):null;
}
export function playbackTarget(target,job,sourceRevision=null){
 if(!target||target.projectId!==job?.id||target.attemptId!==(job.asr_attempt_id??null)||job.input_source?.kind==='text')return null;
 if(typeof sourceRevision!=='string'||!sourceRevision||typeof target.sourceRevision!=='string'||!target.sourceRevision||target.sourceRevision!==sourceRevision)return null;
 if(target.precision==='source-range'&&(!Number.isFinite(target.end)||target.end<target.start))return null;
 return Number.isFinite(target.start)&&target.start>=0?target:null;
}
