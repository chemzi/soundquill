import test from 'node:test';
import assert from 'node:assert/strict';
import {readerEvidence,segmentEvidence,playbackTarget} from '../src/reader-evidence.js';
import {evidenceActionHTML,sourceHTML} from '../src/reader/reading-projection.js';
const first={id:'seg1:0:5',segmentId:'seg1',text:'😀重复原句。',start:0,end:6,timeStart:3,timeEnd:7};
const second={...first,id:'seg2:0:5',segmentId:'seg2',start:6,end:12,timeStart:11,timeEnd:15};
const unit={id:'u',full:first.text+second.text,sentences:[first,second]};
const source={revision:'r',units:[unit]},job={id:'p',asr_attempt_id:'a',input_source:{kind:'media-subtitle'}};
test('repeated quotations resolve their actual source ID and original segment range',()=>{
 const value=readerEvidence(source,'u',second.id);assert.equal(value.start,11);assert.equal(value.segmentId,'seg2');
 assert.equal(readerEvidence(source,'foreign',second.id),null);assert.equal(readerEvidence(source,'u','unknown'),null);
 assert.equal(segmentEvidence(source,'seg2').sentenceId,second.id);
});
test('media project, attempt, revision and missing timestamp cannot cross playback boundary',()=>{
 const target={...readerEvidence(source,'u',second.id),projectId:'p',attemptId:'a'};
 assert.equal(playbackTarget(target,job,'r'),target);
 for(const next of [{...target,projectId:'q'},{...target,attemptId:'old'},{...target,sourceRevision:'old'},{...target,sourceRevision:null},{...target,start:null}])assert.equal(playbackTarget(next,job,'r'),null);
 assert.equal(playbackTarget(target,job,null),null);
 assert.equal(playbackTarget(target,{...job,input_source:{kind:'text'}},'r'),null);
});
test('pure-text and untimed evidence render a real source locator and no fake video',()=>{
 assert.match(evidenceActionHTML([second],false),/data-locate-sentence/);
 assert.doesNotMatch(evidenceActionHTML([second],false),/回听|data-play-sentence|0:00/);
 assert.match(evidenceActionHTML([second],true),/0:11–0:15 · 回听原段/);
 assert.match(evidenceActionHTML([{...second,timeStart:null}],true),/data-locate-sentence/);
});
test('source focus highlights the second identical Unicode sentence without fuzzy matching',()=>{
 const topic={...unit,sourceId:'u',claims:[]};
 assert.equal(sourceHTML(topic,null,{sourceId:'u',sentence:second}),first.text+'<mark class="source-selection" data-sentence-ids="seg2:0:5">'+second.text+'</mark>');
});
