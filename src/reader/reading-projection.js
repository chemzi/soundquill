// One local projection for every reading surface. No provider text is an excerpt.
const escapeHTML=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function resolveSentences(source,ids){
 if(!Array.isArray(ids)||new Set(ids).size!==ids.length)throw new Error('invalid sentence IDs');
 return ids.map(id=>{const sentence=source.sentences.find(s=>s.id===id);if(!sentence||[...source.full].slice(sentence.start,sentence.end).join('')!==sentence.text)throw new Error('unknown or mismatched local sentence: '+id);return {...sentence};});
}
export function projectTopic(seed,source,bundle){
 if(source.id!==seed.sourceId||bundle&&bundle.sourceId!==source.id)throw new Error('wrong source unit');
 if(!bundle)return {...seed,keys:[],roles:[],claims:[]};
 return {...seed,title:bundle.topic.text,gist:bundle.takeaway.text,roles:[...bundle.roles],keys:resolveSentences(source,bundle.excerptSentenceIds),claims:bundle.claims.map(c=>({id:c.id,parentId:c.parentId,title:c.title,text:c.detail,sentenceIds:[...c.sentenceIds],evidence:resolveSentences(source,c.sentenceIds)}))};
}
export function evidenceForTopic(t,claimId){const selected=t.claims.find(c=>c.id===claimId);return selected?selected.evidence:[...new Map(t.claims.flatMap(c=>c.evidence).map(s=>[s.id,s])).values()];}
export function evidenceHTML(sentences,partPrefix='quote'){return sentences.map(s=>`<blockquote data-sentence-id="${escapeHTML(s.id)}" data-reader-part="${escapeHTML(partPrefix+':'+s.id)}">${escapeHTML(s.text)}</blockquote>`).join('');}
export function evidenceActionHTML(sentences,canPlay){
 const seen=new Set(),format=s=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
 return sentences.filter(s=>{const key=canPlay?s.segmentId:s.id;if(seen.has(key))return false;seen.add(key);return true;}).map(s=>{
  const timed=canPlay&&Number.isFinite(s.timeStart)&&Number.isFinite(s.timeEnd)&&s.timeStart>=0&&s.timeEnd>=s.timeStart;
  return `<button class="source-link evidence-action" data-${timed?'play':'locate'}-sentence="${escapeHTML(s.id)}">${timed?format(s.timeStart)+'–'+format(s.timeEnd)+' · 回听原段':'定位来源原句'} ↗</button>`;
 }).join('');
}
export function sourceHTML(t,claimId,sourceFocus=null){
 const chars=[...t.full],ranges=sourceFocus?.sourceId===t.sourceId&&sourceFocus.sentence?[sourceFocus.sentence]:t.claims.find(c=>c.id===claimId)?.evidence||[];
 const sorted=[...ranges].sort((a,b)=>a.start-b.start||a.end-b.end),merged=[];
 for(const s of sorted){if(chars.slice(s.start,s.end).join('')!==s.text)throw new Error('invalid highlight range');const last=merged.at(-1);if(last&&s.start<last.end){last.end=Math.max(last.end,s.end);last.ids.push(s.id);}else merged.push({start:s.start,end:s.end,ids:[s.id]});}
 let at=0,html='';for(const r of merged){html+=escapeHTML(chars.slice(at,r.start).join(''))+`<mark class="source-selection" data-sentence-ids="${escapeHTML(r.ids.join(' '))}">`+escapeHTML(chars.slice(r.start,r.end).join(''))+'</mark>';at=r.end;}return html+escapeHTML(chars.slice(at).join(''));
}
