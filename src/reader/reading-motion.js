// Reading view: paragraph morphs do not assert word alignment across rewrites.
let motionEpoch=0,motionFrame=null,motionItems=[];
const motionDuration=240;
let settledReadingPosition=null;
function rememberReadingPosition(preserveCharacter=false){settledReadingPosition=captureMorphPosition()||settledReadingPosition;if(!preserveCharacter)rememberReflowPosition();}
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
const allowReaderMotion=()=>!reducedMotion.matches&&document.documentElement.dataset.motion!=='reduced';
function captureMorphPosition(){
 const unit=$(current),part=unit?.querySelector('.reading-level:not([hidden]):not(.morph-ghost) [data-reader-part]');
 if(!part?.getClientRects().length)return null;
 const rect=part.getBoundingClientRect(),v=viewport(),readingY=v.top+v.height*.38;
 // Rewritten paragraphs have no word correspondence. Keep their visible start;
 // if it is above the viewport, keep a relative point within the paragraph.
 const fraction=rect.top>=v.top?0:Math.max(0,Math.min(1,(readingY-rect.top)/Math.max(1,rect.height)));
 return {unitId:current,partId:part.dataset.readerPart,fraction,screenFraction:(rect.top+fraction*rect.height-v.top)/v.height};
}
function restoreMorphPosition(anchor){
 if(!anchor)return;
 const unit=$(anchor.unitId),layer=unit?.querySelector('.reading-level:not([hidden]):not(.morph-ghost)');
 const parts=layer?[...layer.querySelectorAll('[data-reader-part]')]:[];
 const part=parts.find(p=>p.dataset.readerPart===anchor.partId)||parts[0];if(!part?.getClientRects().length)return;
 const r=part.getBoundingClientRect(),v=viewport(),target=v.top+anchor.screenFraction*v.height;
 scrollDelta(r.top+r.height*anchor.fraction-target);
 const after=part.getBoundingClientRect();document.body.dataset.motionAnchorError=(after.top+after.height*anchor.fraction-target).toFixed(3);
}
function finishReadingMotion(){
 finishTopicMotion();
 if(!motionItems.length)return;
 const anchor=captureMorphPosition();++motionEpoch;if(motionFrame!==null)cancelAnimationFrame(motionFrame);
 for(const item of motionItems){item.ghost?.remove();item.wrap.style.height='';item.wrap.style.overflow='';item.next.style.opacity='';item.next.style.transform='';}
 motionItems=[];motionFrame=null;busy=false;$('motion-state').hidden=true;document.body.dataset.motion='idle';
 restoreMorphPosition(anchor);
}
function animateReadingChange(change,anchor){
 // A new request cancels every old callback before committing the new layer.
 const oldLabel=layerLabel(level),targetAnchor=(!userScroll&&settledReadingPosition?.unitId===current)?settledReadingPosition:captureMorphPosition();document.body.dataset.motionAnchor=JSON.stringify(targetAnchor);finishReadingMotion();const epoch=++motionEpoch;
 const before=topics.map(t=>{const wrap=$(t.id).querySelector('.morph-body'),el=wrap.querySelector('.reading-level:not([hidden])');return {wrap,height:wrap.getBoundingClientRect().height,clone:el.cloneNode(true),representation:el.dataset.representation};});
 change();userScroll=false;
 restoreMorphPosition(targetAnchor);
 const duration=allowReaderMotion()?motionDuration:0;
 if(!duration){document.body.dataset.motion='reduced';rememberReadingPosition();return;}
 motionItems=before.map(item=>{const next=item.wrap.querySelector('.reading-level:not([hidden])'),height=item.wrap.getBoundingClientRect().height;
  if(next.dataset.representation===item.representation||!item.height||!height)return null;
  const ghost=item.clone;ghost.classList.add('morph-ghost');ghost.setAttribute('aria-hidden','true');ghost.inert=true;ghost.querySelectorAll('[id]').forEach(el=>el.removeAttribute('id'));ghost.removeAttribute('id');ghost.querySelectorAll('[data-reader-part]').forEach(el=>el.removeAttribute('data-reader-part'));
  item.wrap.append(ghost);item.wrap.style.height=item.height+'px';item.wrap.style.overflow='clip';next.style.opacity='0';
  return {...item,next,ghost,endHeight:height};}).filter(Boolean);
 if(!motionItems.length){rememberReadingPosition();return;}
 busy=true;$('motion-state').textContent=oldLabel+' → '+layerLabel(level);$('motion-state').hidden=false;document.body.dataset.motion='running';
 restoreMorphPosition(targetAnchor);
 const start=performance.now();
 function tick(now){if(epoch!==motionEpoch)return;const progress=Math.min(1,(now-start)/duration),ease=1-Math.pow(1-progress,3);
  for(const item of motionItems){item.wrap.style.height=(item.height+(item.endHeight-item.height)*ease)+'px';item.ghost.style.opacity=String(Math.max(0,1-progress*2.6));item.ghost.style.transform=`translateY(${-8*ease}px)`;item.next.style.opacity=String(Math.min(1,progress*2));item.next.style.transform=`translateY(${8*(1-ease)}px)`;}
  restoreMorphPosition(targetAnchor);document.body.dataset.motionProgress=progress.toFixed(3);
  if(progress<1)motionFrame=requestAnimationFrame(tick);else{for(const item of motionItems){item.ghost.remove();item.wrap.style.height='';item.wrap.style.overflow='';item.next.style.opacity='';item.next.style.transform='';}motionItems=[];motionFrame=null;restoreMorphPosition(targetAnchor);rememberReadingPosition();busy=false;document.body.dataset.motion='idle';$('motion-state').hidden=true;}
 }
 motionFrame=requestAnimationFrame(tick);
}
reducedMotion.addEventListener('change',()=>{if(reducedMotion.matches)finishReadingMotion();});
document.addEventListener('wheel',finishReadingMotion,{passive:true});document.addEventListener('touchstart',finishReadingMotion,{passive:true});window.addEventListener('resize',finishReadingMotion);
document.addEventListener('keydown',e=>{if(['ArrowDown','ArrowUp','PageDown','PageUp','Home','End','Escape'].includes(e.key))finishReadingMotion();});
let mapDesign='a';document.body.dataset.mapDesign=mapDesign;
function setMapDesign(next){const anchor=captureMapAnchor();mapDesign=next;document.body.dataset.mapDesign=next;$('map-design-a').setAttribute('aria-pressed',next==='a');$('map-design-b').setAttribute('aria-pressed',next==='b');restoreMapAnchor(anchor,{focus:false});}
$('map-design-a').onclick=()=>setMapDesign('a');$('map-design-b').onclick=()=>setMapDesign('b');
function refreshMapQuote(){
 const note=$('map-source-note');if(note.hidden)return;
 const t=topics.map(t=>topic(t.id)).find(t=>t.claims.some(c=>c.id===note.dataset.claimId)),c=t?.claims.find(c=>c.id===note.dataset.claimId);
 if(!c){note.hidden=true;note.replaceChildren();return;}
 const html=`<button class="icon-btn close-map-note" aria-label="${esc(tr('common.close'))}">×</button><small>${esc(bilingual('来源原句','Verbatim source'))} · ${esc(topicTime(t))}</small><h3>${esc(c.title)}</h3>${evidenceWithActions(c.evidence,'map-quote')}<p>${esc(bilingual('请结合完整来源核对这段引文。','Check this quote against the complete source.'))}</p><button class="btn" data-source="${t.id}" data-claim="${c.id}">${esc(tr('reader.viewInFull'))} ↗</button>`;
 if(note.innerHTML!==html)note.innerHTML=html;
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-map-quote]');if(b){const t=topics.map(t=>topic(t.id)).find(t=>t.claims.some(c=>c.id===b.dataset.mapQuote)),c=t?.claims.find(c=>c.id===b.dataset.mapQuote);if(!c)return;current=t.id;selectedClaim=c.id;mapCursor=b.id;sync();$('map-source-note').dataset.claimId=c.id;$('map-source-note').hidden=false;refreshMapQuote();}else if(e.target.closest('.close-map-note')||e.target.closest('[data-source]'))$('map-source-note').hidden=true;});
