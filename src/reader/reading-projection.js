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
const validTime=s=>Number.isFinite(s.timeStart)&&Number.isFinite(s.timeEnd)&&s.timeStart>=0&&s.timeEnd>=s.timeStart;
const audioChunk=s=>s.timingSource==='sensevoice-observed-chunk-window';
const formatTime=s=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
export function citationRanges(sentences){
 const sorted=sentences.filter(validTime).sort((a,b)=>a.timeStart-b.timeStart||a.start-b.start);
 const ranges=[];
 for(const sentence of sorted){
  const last=ranges.at(-1);
  if(!last||audioChunk(last.end)||audioChunk(sentence)||sentence.timeStart-last.end.timeEnd>15)ranges.push({first:sentence,end:sentence});
  else if(sentence.timeEnd>last.end.timeEnd)last.end=sentence;
 }
 return ranges;
}
export function evidenceActionHTML(sentences,canPlay,label=zh=>zh,{compact=false,origin=false}={}){
 if(!sentences.length)return '';
 const ranges=citationRanges(sentences);
 const source=label('原文','Source');
 const locate=label('定位原文','Jump to source');
 const chip=(first,end=null)=>{
  const play=canPlay&&end;
  const window=first===end&&audioChunk(first);
  const time=end?`${formatTime(first.timeStart)}–${formatTime(end.timeEnd)}`:source;
  const content=window?`${time} · ${label('音频分片','Audio chunk')}`:time;
  const description=play?(window?label('回听整个音频分片','Play the whole audio chunk'):label('回听原声','Play original audio')):locate;
  const endpoint=play&&end.id!==first.id?` data-end-sentence="${escapeHTML(end.id)}"`:'';
  return `<button type="button" class="citation" data-${play?'play':'locate'}-sentence="${escapeHTML(first.id)}"${endpoint} title="${escapeHTML(description)}" aria-label="${escapeHTML(content+' · '+description)}">${escapeHTML(content)}</button>`;
 };
 if(!ranges.length)return chip(sentences.reduce((first,s)=>s.start<first.start?s:first));
 const compactSingle=compact&&!ranges.some(({first})=>audioChunk(first));
 const visible=ranges.slice(0,compactSingle?1:2).map(({first,end})=>chip(first,end)).join('');
 const extra=ranges.slice(2);
 const more=!compactSingle&&extra.length?`<details class="citation-more"><summary class="citation" aria-label="${escapeHTML(label(`展开另外 ${extra.length} 个时段`,`Show ${extra.length} more times`))}">+${extra.length}</summary><span class="citation-extra">${extra.map(({first,end})=>chip(first,end)).join('')}</span></details>`:'';
 const original=origin&&canPlay?`<button type="button" class="citation-origin" data-locate-sentence="${escapeHTML(ranges[0].first.id)}" title="${escapeHTML(locate)}">${escapeHTML(source)}</button>`:'';
 return visible+more+original;
}
export function sourceHTML(t,claimId,sourceFocus=null,playback=[]){
 const chars=[...t.full],ranges=sourceFocus?.sourceId===t.sourceId&&sourceFocus.sentence?[sourceFocus.sentence]:t.claims.find(c=>c.id===claimId)?.evidence||[];
 const sorted=[...ranges].sort((a,b)=>a.start-b.start||a.end-b.end),merged=[];
 for(const s of sorted){if(chars.slice(s.start,s.end).join('')!==s.text)throw new Error('invalid highlight range');const last=merged.at(-1);if(last&&s.start<last.end){last.end=Math.max(last.end,s.end);last.ids.push(s.id);}else merged.push({start:s.start,end:s.end,ids:[s.id]});}
 const inserts=[...playback];
 for(const r of merged){
  inserts.push({position:r.start,order:2,html:`<mark class="source-selection" data-sentence-ids="${escapeHTML(r.ids.join(' '))}">`},
   {position:r.end,order:0,html:'</mark>'});
 }
 inserts.sort((a,b)=>a.position-b.position||a.order-b.order);
 let at=0,html='';
 for(const insert of inserts){html+=escapeHTML(chars.slice(at,insert.position).join(''))+insert.html;at=insert.position;}
 return html+escapeHTML(chars.slice(at).join(''));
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
 if(!groups.length)return `<p class="key-empty">${escapeHTML(label('本段暂无关键原话。','No excerpts for this section.'))}</p>`;
 return groups.map(g=>`<article class="key-excerpt"><div class="key-excerpt-text">${g.sentences.map(s=>`<p class="key-text" data-reader-part="key:${escapeHTML(s.id)}" data-key-id="${escapeHTML(s.id)}">${escapeHTML(s.text)}</p>`).join('')}</div>${evidenceActionHTML(g.sentences,canPlay,label,{compact:true})}<details class="key-context"><summary>${escapeHTML(label('对照上下文','View surrounding context'))}</summary>${g.before?`<p><small>${escapeHTML(label('前一句','Previous sentence'))}</small>${escapeHTML(g.before.text)}</p>`:''}<blockquote>${g.sentences.map(s=>escapeHTML(s.text)).join('')}</blockquote>${g.after?`<p><small>${escapeHTML(label('后一句','Next sentence'))}</small>${escapeHTML(g.after.text)}</p>`:''}</details></article>`).join('');
}
