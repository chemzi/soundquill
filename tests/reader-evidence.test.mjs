import test from 'node:test';
import assert from 'node:assert/strict';
import {readerEvidence,segmentEvidence,playbackTarget} from '../src/reader-evidence.js';
import {citationRanges,evidenceActionHTML,sourceHTML} from '../src/reader/reading-projection.js';
const first={id:'seg1:0:5',segmentId:'seg1',text:'😀重复原句。',start:0,end:6,timeStart:3,timeEnd:7};
const second={...first,id:'seg2:0:5',segmentId:'seg2',start:6,end:12,timeStart:11,timeEnd:15};
const unit={id:'u',full:first.text+second.text,sentences:[first,second]};
const source={revision:'r',units:[unit]},job={id:'p',asr_attempt_id:'a',input_source:{kind:'media-subtitle'}};
test('repeated quotations resolve their actual source ID and original segment range',()=>{
 const value=readerEvidence(source,'u',second.id);assert.equal(value.start,11);assert.equal(value.segmentId,'seg2');
 assert.equal(readerEvidence(source,'foreign',second.id),null);assert.equal(readerEvidence(source,'u','unknown'),null);
 assert.equal(segmentEvidence(source,'seg2').sentenceId,second.id);
});
test('merged playback endpoints come from the same current unit in time order',()=>{
 const range=readerEvidence(source,'u',first.id,second.id);
 assert.deepEqual([range.start,range.end,range.precision],[3,15,'source-range']);
 for(const ids of [[first.id,'foreign'],[second.id,first.id],[undefined,second.id],[first.id,null]]){
  assert.equal(readerEvidence(source,'u',...ids),null);
 }
 const timed={...range,projectId:'p',attemptId:'a'};
 assert.equal(playbackTarget(timed,job,'r'),timed);
 assert.equal(playbackTarget({...timed,end:2},job,'r'),null);
});
test('media project, attempt, revision and missing timestamp cannot cross playback boundary',()=>{
 const target={...readerEvidence(source,'u',second.id),projectId:'p',attemptId:'a'};
 assert.equal(playbackTarget(target,job,'r'),target);
 for(const next of [{...target,projectId:'q'},{...target,attemptId:'old'},{...target,sourceRevision:'old'},{...target,sourceRevision:null},{...target,start:null}])assert.equal(playbackTarget(next,job,'r'),null);
 assert.equal(playbackTarget(target,job,null),null);
 assert.equal(playbackTarget(target,{...job,input_source:{kind:'text'}},'r'),null);
});
test('pure-text and untimed evidence render a real source locator and no fake video',()=>{
 const subtitle=evidenceActionHTML([second],false);
 assert.match(subtitle,/data-locate-sentence/);
 assert.match(subtitle,/>0:11–0:15</);
 assert.doesNotMatch(subtitle,/回听|data-play-sentence/);
 assert.match(evidenceActionHTML([second],true),/data-play-sentence[^>]*>0:11–0:15</);
 const text=evidenceActionHTML([{...second,timeStart:null},{...first,timeStart:null}],true);
 assert.equal((text.match(/class="citation"/g)||[]).length,1);
 assert.match(text,/data-locate-sentence="seg1:0:5"[^>]*>原文</);
});
test('citations sort, coalesce overlaps and 15-second gaps, then disclose remaining ranges',()=>{
 const gap15={...first,id:'third',timeStart:30,timeEnd:33};
 const inside={...first,id:'inside',timeStart:30,timeEnd:31};
 const gapOver15={...first,id:'fourth',timeStart:48.1,timeEnd:52};
 const extra={...first,id:'fifth',timeStart:70,timeEnd:79};
 const unsorted=[extra,gapOver15,second,inside,gap15,first,second];
 assert.deepEqual(citationRanges(unsorted).map(r=>[r.first.id,r.end.id]),[[first.id,'third'],['fourth','fourth'],['fifth','fifth']]);
 const html=evidenceActionHTML(unsorted,true,undefined,{origin:true});
 assert.match(html,/data-end-sentence="third"[^>]*>0:03–0:33</);
 assert.match(html,/>0:48–0:52<\/button><details class="citation-more">/);
 assert.match(html,/>\+1<\/summary><span class="citation-extra">/);
 assert.match(html,/class="citation-origin"/);
 assert.doesNotMatch(html,/回听原段|↗/);
});
test('source focus highlights the second identical Unicode sentence without fuzzy matching',()=>{
 const topic={...unit,sourceId:'u',claims:[]};
 assert.equal(sourceHTML(topic,null,{sourceId:'u',sentence:second}),first.text+'<mark class="source-selection" data-sentence-ids="seg2:0:5">'+second.text+'</mark>');
});
