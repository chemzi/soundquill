import test from 'node:test';
import assert from 'node:assert/strict';
import {evidenceActionHTML,keyExcerptGroups,keyExcerptsHTML,sourceHTML} from '../src/reader/reading-projection.js';
function fixture(texts){let at=0;return {id:'unit',full:texts.join('\n'),sentences:texts.map((text,i)=>{const s={id:'s'+i,text,start:at,end:at+[...text].length};at=s.end+1;return s;})};}
const source=fixture(['WEBVTT','23:33:21.580 --> 23:33:23.780','投资合计七千亿美元。','23:33:23.780 --> 23:33:25.260','差不多是去年的两倍','23:33:25.260 --> 23:33:27.160','耗电也大幅增加。']);
test('subtitle timing neighbors are skipped without changing source ranges or selected groups',()=>{const before=JSON.stringify(source),g=keyExcerptGroups(source,['s4']);assert.equal(g[0].before.id,'s2');assert.equal(g[0].after.id,'s6');assert.equal(JSON.stringify(source),before);assert.equal(g[0].sentences[0].start,source.sentences[4].start);assert.doesNotMatch(keyExcerptsHTML(source,['s4']),/23:33|WEBVTT/);});
test('metadata gaps remain distinct and ordinary timestamp discussion is retained',()=>{assert.equal(keyExcerptGroups(source,['s2','s4']).length,2);const s=fixture(['会议在23:33开始。','选中句。','00:00:01.000 --> 00:00:02.000 是示例语法。']);const g=keyExcerptGroups(s,['s1'])[0];assert.equal(g.before.id,'s0');assert.equal(g.after.id,'s2');});
test('explicit source focus overrides claim highlight and preserves emoji offsets exactly',()=>{const s=fixture(['😀前文','00:00:01.000 --> 00:00:02.000','目标原句','尾句']);const t={sourceId:s.id,full:s.full,claims:[{id:'c',evidence:[s.sentences[3]]}]};const html=sourceHTML(t,'c',{sourceId:s.id,sentence:s.sentences[2]});assert.match(html,/<mark[^>]+data-sentence-ids="s2">目标原句<\/mark>/);assert.doesNotMatch(html,/<mark[^>]*>尾句/);assert.throws(()=>sourceHTML(t,'c',{sourceId:s.id,sentence:{...s.sentences[2],start:0}}),/invalid highlight/);});
test('full-source playback stays outside the highlighted sentence at a shared boundary',()=>{
 const t={sourceId:'u',full:'😀甲。乙。',claims:[]};
 const playback=[{position:3,order:1,html:' <button data-play-sentence="a">0:00–0:01</button> '}];
 const focus={sourceId:'u',sentence:{id:'b',text:'乙。',start:3,end:5}};
 assert.equal(sourceHTML(t,null,focus,playback),
  '😀甲。 <button data-play-sentence="a">0:00–0:01</button> <mark class="source-selection" data-sentence-ids="b">乙。</mark>');
});
test('coarse SenseVoice playback is labelled as an entire audio chunk',()=>{
 const sentence={id:'s',timeStart:20,timeEnd:40,timingSource:'sensevoice-observed-chunk-window'};
 const html=evidenceActionHTML([{id:'previous',timeStart:18,timeEnd:19},sentence],true,undefined,{compact:true});
 assert.match(html,/>0:18–0:19<\/button>/);
 assert.match(html,/>0:20–0:40 · 音频分片<\/button>/);
 assert.match(html,/title="回听整个音频分片"/);
});
