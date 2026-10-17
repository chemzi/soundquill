import test from 'node:test';
import assert from 'node:assert/strict';
import {protectedFileUrl,subtitleRows} from '../src/subtitle-reading.js';

const parent={segment_id:'seg000038',text:'前句。跨界关键词，后句。',start:0,end:5};
const layout={status:'ready',cues:[
 {cue_id:'a',parent_segment_id:parent.segment_id,parent_index:0,start_char:0,end_char:5,text:'前句。跨界',start:0,end:2},
 {cue_id:'b',parent_segment_id:parent.segment_id,parent_index:0,start_char:5,end_char:13,text:'关键词，后句。',start:2,end:5},
]};

test('capability preserves the explicit reading layout query',()=>{
 const url=new URL(protectedFileUrl('http://127.0.0.1:8766','/api/jobs/public/export/vtt?layout=reading','synthetic-cap'));
 assert.equal(url.searchParams.get('layout'),'reading');assert.equal(url.searchParams.get('cap'),'synthetic-cap');
 assert.equal(protectedFileUrl('http://127.0.0.1:8766','/api/jobs/public/media',''),undefined);
});

test('cross-cut search keeps the parent identity and only one original anchor',()=>{
 const text=Array.from(parent.text);layout.cues[1].end_char=text.length;
 const rows=subtitleRows([parent],layout,{query:'跨界关键词'});
 assert.equal(rows.length,2);assert.equal(rows.map(row=>row.text).join(''),parent.text);
 assert.deepEqual(rows.map(row=>row.parent.segment_id),['seg000038','seg000038']);
 assert.deepEqual(rows.map(row=>row.anchor_id),['source-cue-0',undefined]);
 assert.equal(parent.text,'前句。跨界关键词，后句。');
});

test('stale or incomplete subtitle layout cannot replace the current source',()=>{
 const rows=subtitleRows([parent],{...layout,cues:[{...layout.cues[0],text:'另一份来源'}]});
 assert.equal(rows.length,1);assert.equal(rows[0].text,parent.text);
 assert.equal(rows[0].parent.segment_id,'seg000038');
});

test('Unicode character ranges and source anchors above 600 remain original',()=>{
 const segments=Array.from({length:602},(_,i)=>({segment_id:`seg${String(i+1).padStart(6,'0')}`,text:i===601?'甲😀，乙。':'公开来源',start:i,end:i+1}));
 const row=segments[601];const projection={status:'ready',cues:[
  {cue_id:'emoji-a',parent_segment_id:row.segment_id,parent_index:601,start_char:0,end_char:3,text:'甲😀，',start:601,end:601.5},
  {cue_id:'emoji-b',parent_segment_id:row.segment_id,parent_index:601,start_char:3,end_char:5,text:'乙。',start:601.5,end:602},
 ]};
 assert.equal(subtitleRows(segments,projection).length,600);
 const rows=subtitleRows(segments,projection,{query:'😀，乙'});
 assert.equal(rows.length,2);assert.equal(rows[0].anchor_id,'source-cue-601');
 assert.equal(rows.map(item=>item.text).join(''),'甲😀，乙。');
});
