import test from 'node:test';import assert from 'node:assert/strict';
import {readingData,validateReaderTask,projectBundle} from '../src/reader/reader-data.js';
import {sourceHTML,evidenceHTML} from '../src/reader/reading-projection.js';
const full='😀原句。相同原句。相同原句。条件保留。';
const parts=['😀原句。','相同原句。','相同原句。','条件保留。'];let at=0;
const unit={id:'u',topicId:'topic-u',speakerId:null,full,start:null,end:null,sentences:parts.map((text,i)=>{const start=at;at+=[...text].length;return {id:'s'+i,text,start,end:at,segmentId:i<2?'seg1':'seg2'};})};
const source={revision:'r1',units:[unit]},seed=readingData(source,'合成').topics[0];
const outline={revision:'sk1',title:'主题',conditionIds:['s3'],claims:[{id:'c1',parentId:'topic-u',title:'要点',sentenceIds:['s0']}]};
const v={schema:'reader-v1',sourceRevision:'r1',sourceId:'u',skeletonRevision:'sk1',speakerId:null,conditionIds:['s3'],title:'主题',takeaway:'归纳',excerptSentenceIds:['s0','s1','s2'],roles:['观点'],claims:[{id:'c1',parentId:'topic-u',title:'要点',detail:'解释',sentenceIds:['s2']}]};
test('emoji codepoint ranges and repeated exact sentence IDs share quote/highlight projection',()=>{
 assert(validateReaderTask({status:'ready',value:v},'bundle',source,unit,outline));
 const t=projectBundle(seed,unit,v);assert.equal(t.claims[0].evidence[0].id,'s2');
 assert.match(sourceHTML(t,'c1'),/😀原句。相同原句。<mark[^>]+>相同原句。<\/mark>条件保留。/);
 assert.match(evidenceHTML(t.claims[0].evidence),/data-sentence-id="s2"/);assert.equal(t.keys.length,3);
});
test('one key, no roles, legitimate changed source ID are consumed dynamically',()=>{
 const next={...v,excerptSentenceIds:['s3'],roles:[],claims:[{...v.claims[0],sentenceIds:['s0','s3']}]};
 assert(validateReaderTask({status:'ready',value:next},'bundle',source,unit,outline));
 const t=projectBundle(seed,unit,next);assert.equal(t.keys.length,1);assert.deepEqual(t.roles,[]);assert.deepEqual(t.claims[0].evidence.map(x=>x.id),['s0','s3']);
});
test('unknown, cross-version, wrong-parent and null results never render as accepted',()=>{
 for(const next of [{...v,sourceRevision:'old'},{...v,claims:[null]},{...v,claims:[{...v.claims[0],parentId:'foreign'}]},{...v,excerptSentenceIds:['unknown']},{...v,claims:[{...v.claims[0],id:'invented'}]}])assert.equal(validateReaderTask({status:'ready',value:next},'bundle',source,unit,outline),false);
});
test('old source without layers remains full and does not fabricate quotations or timestamps',()=>{
 assert.equal(seed.full,full);assert.equal(seed.claims.length,0);assert.equal(seed.keys.length,0);assert.equal(seed.time,'无来源时码');assert.equal(seed.concise,'');
});
