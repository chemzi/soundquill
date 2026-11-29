import test from 'node:test';
import assert from 'node:assert/strict';
import {keyExcerptGroups,keyExcerptsHTML} from '../src/reader/reading-projection.js';
const texts=['讨论方案。','这个方案只适用于小组。','至少保留10条记录。','另外一个话题。','<script>不是代码</script>'];
let at=0;const sentences=texts.map((text,i)=>{const s={id:'s'+i,text,start:at,end:at+[...text].length};at=s.end;return s;});
const source={id:'u',full:texts.join(''),sentences};
test('excerpt source order, contiguous runs and context remain distinct',()=>{
 const g=keyExcerptGroups(source,['s4','s2','s1']);assert.deepEqual(g.map(x=>x.sentences.map(s=>s.id)),[['s1','s2'],['s4']]);assert.equal(g[0].before.id,'s0');assert.equal(g[0].after.id,'s3');assert.equal(g[1].after,null);
});
test('empty, invalid, duplicate and mismatched selections do not invent quotes',()=>{
 assert.deepEqual(keyExcerptGroups(source,[]),[]);assert.match(keyExcerptsHTML(source,[]),/class="key-empty"/);
 for(const ids of [['no'],['s1','s1']])assert.throws(()=>keyExcerptGroups(source,ids));
 assert.throws(()=>keyExcerptGroups({...source,full:'bad'},['s1']));
});
test('rendered quotes escape source and expose source locator without invented times',()=>{
 const html=keyExcerptsHTML(source,['s4','s1'],true);assert.doesNotMatch(html,/<script>|data-play-sentence/);assert.match(html,/&lt;script&gt;/);assert.match(html,/data-locate-sentence="s1"/);assert.equal((html.match(/<article class="key-excerpt">/g)||[]).length,2);assert.equal((html.match(/class="citation"/g)||[]).length,2);assert.match(html,/对照上下文/);
});
