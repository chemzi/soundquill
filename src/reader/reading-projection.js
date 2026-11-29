// One local projection for every reading surface. No provider text is an excerpt.
const escapeHTML=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function resolveSentences(source,ids){
 if(!Array.isArray(ids)||new Set(ids).size!==ids.length)throw new Error('invalid sentence IDs');
 return ids.map(id=>{const sentence=source.sentences.find(s=>s.id===id);if(!sentence||[...source.full].slice(sentence.start,sentence.end).join('')!==sentence.text)throw new Error('unknown or mismatched local sentence: '+id);return {...sentence};});
}
export function projectTopic(seed,source,bundle){
 if(source.id!==seed.sourceId||bundle&&bundle.sourceId!==source.id)throw new Error('wrong source unit');
 if(!bundle)return {...seed,keys:[],roles:[],claims:[]};
 return {...seed,title:bundle.topic.text,gist:bundle.takeaway.text,roles:[...bundle.roles],keys:resolveSentences(source,bundle.excerptSentenceIds).sort((a,b)=>a.start-b.start),claims:bundle.claims.map(c=>({id:c.id,parentId:c.parentId,title:c.title,text:c.detail,sentenceIds:[...c.sentenceIds],evidence:resolveSentences(source,c.sentenceIds)}))};
}
export function evidenceForTopic(t,claimId){const selected=t.claims.find(c=>c.id===claimId);return selected?selected.evidence:[...new Map(t.claims.flatMap(c=>c.evidence).map(s=>[s.id,s])).values()];}
export function evidenceHTML(sentences,partPrefix='quote'){return sentences.map(s=>`<blockquote data-sentence-id="${escapeHTML(s.id)}" data-reader-part="${escapeHTML(partPrefix+':'+s.id)}">${escapeHTML(s.text)}</blockquote>`).join('');}
export function evidenceActionHTML(sentences,canPlay,label=zh=>zh){
 const seen=new Set(),format=s=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
 return sentences.filter(s=>{const key=canPlay?s.segmentId:s.id;if(seen.has(key))return false;seen.add(key);return true;}).map(s=>{
  const timed=canPlay&&Number.isFinite(s.timeStart)&&Number.isFinite(s.timeEnd)&&s.timeStart>=0&&s.timeEnd>=s.timeStart;
  const time=timed?`${format(s.timeStart)}–${format(s.timeEnd)}`:'';
  const action=timed?`${time} · ${label('回听原段','Play source')}`:label('定位来源原句','Jump to source');
  return `<button class="source-link evidence-action" data-${timed?'play':'locate'}-sentence="${escapeHTML(s.id)}">${escapeHTML(action)} ↗</button>`;
 }).join('');
}
export function sourceHTML(t,claimId,sourceFocus=null){
 const chars=[...t.full],ranges=sourceFocus?.sourceId===t.sourceId&&sourceFocus.sentence?[sourceFocus.sentence]:t.claims.find(c=>c.id===claimId)?.evidence||[];
 const sorted=[...ranges].sort((a,b)=>a.start-b.start||a.end-b.end),merged=[];
 for(const s of sorted){if(chars.slice(s.start,s.end).join('')!==s.text)throw new Error('invalid highlight range');const last=merged.at(-1);if(last&&s.start<last.end){last.end=Math.max(last.end,s.end);last.ids.push(s.id);}else merged.push({start:s.start,end:s.end,ids:[s.id]});}
 let at=0,html='';for(const r of merged){html+=escapeHTML(chars.slice(at,r.start).join(''))+`<mark class="source-selection" data-sentence-ids="${escapeHTML(r.ids.join(' '))}">`+escapeHTML(chars.slice(r.start,r.end).join(''))+'</mark>';at=r.end;}return html+escapeHTML(chars.slice(at).join(''));
}

// Skip only complete WebVTT metadata rows in contextual navigation. Source and IDs stay intact.
function subtitleMetadata(text){return /^(?:WEBVTT|(?:\d{2,}:)?\d{2}:\d{2}\.\d{3}\s+-->\s+(?:\d{2,}:)?\d{2}:\d{2}\.\d{3})$/.test(text.trim());}
function contextNeighbor(source,index,direction){for(let i=index+direction;i>=0&&i<source.sentences.length;i+=direction){const s=source.sentences[i];if(!subtitleMetadata(s.text))return {...s};}return null;}
// Separate source spans must never look like continuous prose.
export function keyExcerptGroups(source,ids){
 const selected=new Set(resolveSentences(source,ids).map(s=>s.id)),groups=[];
 source.sentences.forEach((s,i)=>{if(!selected.has(s.id))return;let g=groups.at(-1);if(!g||g.lastIndex!==i-1){g={sentences:[],firstIndex:i,lastIndex:i};groups.push(g);}g.sentences.push({...s});g.lastIndex=i;});
 return groups.map(g=>({...g,before:contextNeighbor(source,g.firstIndex,-1),after:contextNeighbor(source,g.lastIndex,1)}));
}
export function keyExcerptsHTML(source,ids,canPlay=false,label=zh=>zh){
 const groups=keyExcerptGroups(source,ids);
 if(!groups.length)return `<p class="key-empty">${escapeHTML(label('本段没有已选关键原话。可读全文；不会用摘要或零碎句子填充。','No excerpts are selected for this section. The full source is available.'))}</p>`;
 return groups.map((g,i)=>`<article class="key-excerpt"><small class="key-excerpt-label">${escapeHTML(label(`原话片段 ${i+1}`,`Excerpt ${i+1}`)+(i?label(' · 与上一片段不连续',' · Separate from previous excerpt'):''))}</small><div class="key-excerpt-text">${g.sentences.map(s=>`<p class="key-text" data-reader-part="key:${escapeHTML(s.id)}" data-key-id="${escapeHTML(s.id)}">${escapeHTML(s.text)}</p>`).join('')}</div>${evidenceActionHTML([g.sentences[0]],canPlay,label)}<details class="key-context"><summary>${escapeHTML(label('对照上下文','View surrounding context'))}</summary><p class="key-context-note">${escapeHTML(label('以下为邻近原文（跳过独立字幕时间行），不代表另选关键句；完整语境请定位来源。','Nearby source text skips standalone subtitle timestamps. Jump to the full source for complete context.'))}</p>${g.before?`<p><small>${escapeHTML(label('前一句','Previous sentence'))}</small>${escapeHTML(g.before.text)}</p>`:''}<blockquote>${g.sentences.map(s=>escapeHTML(s.text)).join('')}</blockquote>${g.after?`<p><small>${escapeHTML(label('后一句','Next sentence'))}</small>${escapeHTML(g.after.text)}</p>`:''}</details></article>`).join('');
}
