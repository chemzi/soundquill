// Resolve only current local source identities. Never locate repeated text by search.
export function readerEvidence(source,sourceId,sentenceId){
 const unit=source?.units?.find(u=>u.id===sourceId);
 const sentence=sentenceId?unit?.sentences.find(s=>s.id===sentenceId):unit?.sentences[0];
 if(!sentence)return null;
 const timed=Number.isFinite(sentence.timeStart)&&Number.isFinite(sentence.timeEnd)&&sentence.timeStart>=0&&sentence.timeEnd>=sentence.timeStart;
 return {sourceRevision:source.revision,sourceId:unit.id,sentenceId:sentence.id,segmentId:sentence.segmentId,
  start:timed?sentence.timeStart:null,end:timed?sentence.timeEnd:null,precision:'original-segment'};
}
export function segmentEvidence(source,segmentId){
 const unit=source?.units?.find(u=>u.sentences.some(s=>s.segmentId===segmentId));
 const sentence=unit?.sentences.find(s=>s.segmentId===segmentId);
 return sentence?readerEvidence(source,unit.id,sentence.id):null;
}
export function playbackTarget(target,job,sourceRevision=null){
 if(!target||target.projectId!==job?.id||target.attemptId!==(job.asr_attempt_id??null)||job.input_source?.kind==='text')return null;
 if(typeof sourceRevision!=='string'||!sourceRevision||typeof target.sourceRevision!=='string'||!target.sourceRevision||target.sourceRevision!==sourceRevision)return null;
 return Number.isFinite(target.start)&&target.start>=0?target:null;
}
