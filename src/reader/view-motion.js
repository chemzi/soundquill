// Topic/paragraph transitions share topic IDs, not a fabricated word alignment.
let topicMotionFrame=null,topicMotionEpoch=0,topicMotionItems=[],topicReadingBookmark=null,topicMotionFocus=null;
const topicMotionLog=[];
let settledMapPositions=new Map();
function rememberMapPositions(){if(view!=='map')return;settledMapPositions=new Map([...document.querySelectorAll('#map-tree button[id],#map-tree summary')].filter(el=>el.getClientRects().length).map(el=>[el.id||el.parentElement.id,captureMapAnchor(el)]));}
function topicSurface(id){
 if(view==='topics')return $('card-'+id);
 if(view==='map')return (id===current&&selectedClaim&&$('node-'+selectedClaim)?.getClientRects().length)?$('node-'+selectedClaim).closest('.map-claim'):$('map-'+id);
 return id===current&&selectedClaim&&level==='points'?$(selectedClaim):$(id);
}
function stableReadingPosition(){return !userScroll&&settledReadingPosition?.unitId===current?{...settledReadingPosition}:captureMorphPosition();}
function topicSnapshot(){const s=snapshot();if(view==='reading')s.morph=stableReadingPosition();else if(view==='topics'){const r=$('card-'+current).getBoundingClientRect();s.cardTop=r.top;}return s;}
function finishTopicMotion(reason='cancel'){
 if(topicMotionFrame!==null)cancelAnimationFrame(topicMotionFrame);topicMotionFrame=null;++topicMotionEpoch;
 for(const x of topicMotionItems){x.overlay.remove();x.target.style.visibility=x.visibility;}
 if(reason==='complete'&&document.activeElement===document.body&&topicMotionFocus)$(topicMotionFocus)?.focus({preventScroll:true});topicMotionFocus=null;
 if(topicMotionItems.length)topicMotionLog.push({event:reason,view,current});
 topicMotionItems=[];busy=false;document.body.dataset.topicMotion='idle';$('motion-state').hidden=true;
 if(reason==='complete')rememberMapPositions();
 document.body.dataset.topicMotionLog=JSON.stringify(topicMotionLog.slice(-20));
}
function cloneTopicSurface(el){const clone=el.cloneNode(true);clone.removeAttribute('id');clone.querySelectorAll('[id]').forEach(n=>n.removeAttribute('id'));clone.querySelectorAll('[data-reader-unit],[data-reader-part]').forEach(n=>{n.removeAttribute('data-reader-unit');n.removeAttribute('data-reader-part');});clone.removeAttribute('data-reader-unit');clone.inert=true;clone.setAttribute('aria-hidden','true');return clone;}
function transitionTopicView(commit){
 finishReadingMotion();
 if(view==='reading'){const a=stableReadingPosition();restoreMorphPosition(a);}
 const before=new Map(topics.map(t=>{const el=topicSurface(t.id);return [t.id,{rect:el.getBoundingClientRect(),clone:cloneTopicSurface(el)}];}));
 const from=view;commit();rememberMapPositions();topicMotionFocus=document.activeElement?.id;userScroll=false;
 const duration=reducedMotion.matches?0:motionDuration;
 topicMotionLog.push({event:'start',from,to:view,current,duration});
 if(!duration){document.body.dataset.topicMotion='reduced';document.body.dataset.topicMotionSample=JSON.stringify({from,to:view,current,frames:0,elapsed:0,duration:0,overlayCount:0});document.body.dataset.topicMotionLog=JSON.stringify(topicMotionLog.slice(-20));return;}
 const epoch=++topicMotionEpoch,cut=viewport().top;
 for(const t of topics){const old=before.get(t.id),target=topicSurface(t.id),end=target.getBoundingClientRect();
  if(!old||end.height===0||old.rect.height===0)continue;
  if(t.id!==current&&!(old.rect.bottom>cut&&old.rect.top<innerHeight&&end.bottom>cut&&end.top<innerHeight))continue;
  const overlay=document.createElement('div');overlay.className='topic-morph-overlay';overlay.inert=true;overlay.setAttribute('aria-hidden','true');
  Object.assign(overlay.style,{position:'fixed',zIndex:'25',pointerEvents:'none',overflow:'hidden',background:'var(--paper, #fafbf6)',borderRadius:'8px',boxSizing:'border-box'});
  const incoming=cloneTopicSurface(target);for(const clone of [old.clone,incoming])Object.assign(clone.style,{position:'absolute',inset:'0 auto auto 0',margin:'0',width:'100%',maxWidth:'none',boxSizing:'border-box',transform:'none'});
  incoming.style.opacity='0';overlay.append(old.clone,incoming);document.body.append(overlay);
  const visibility=target.style.visibility;target.style.visibility='hidden';topicMotionItems.push({overlay,target,visibility,old:old.clone,incoming,start:old.rect,end});
 }
 busy=true;document.body.dataset.topicMotion='running';$('motion-state').hidden=false;const names={reading:'当前段落',topics:'主题',map:'要点导图'};$('motion-state').textContent=names[from]+' → '+names[view]+' · 同一内容';
 const start=performance.now();let frames=0;
 function tick(now){if(epoch!==topicMotionEpoch)return;const p=Math.min(1,(now-start)/duration),e=p*p*(3-2*p);
  for(const x of topicMotionItems){for(const k of ['left','top','width','height'])x.overlay.style[k]=(x.start[k]+(x.end[k]-x.start[k])*e)+'px';x.old.style.opacity=String(Math.max(0,1-p*3));x.incoming.style.opacity=String(Math.max(0,Math.min(1,(p-.34)/.5)));}
  frames++;document.body.dataset.topicMotionProgress=p.toFixed(3);document.body.dataset.topicMotionSample=JSON.stringify({from,to:view,current,frames,elapsed:now-start,duration,overlayCount:topicMotionItems.length});
  if(p<1)topicMotionFrame=requestAnimationFrame(tick);else finishTopicMotion('complete');
 }
 tick(start); // No unpositioned overlay flash before the first frame.
}
const originalSwitchLevel=switchLevel,originalBack=back;
let lastMapSnapshot=null;
function restoreTopicSnapshot(s){
 closeDrawer();sourceFocus=s.sourceFocus||null;level=s.level;view=s.view;current=s.current;selectedClaim=s.selectedClaim;quotes=new Set(s.quotes);localFull=new Set(s.localFull);mapCursor=s.mapCursor;collapsedMapAnchor=s.collapsedMapAnchor;
 if(s.mapOpen)document.querySelectorAll('.map-sub').forEach(el=>el.open=s.mapOpen.includes(el.id));sync();
 if(view==='reading'){const restored=restoreContentAnchor(canvas(),s.anchor,viewport(),scrollDelta);if(restored?.precision!=='character'&&s.morph)restoreMorphPosition(s.morph);rememberReadingPosition();}
 else if(view==='map')restoreMapAnchor(s.mapAnchor,{focus:false});
 else if(Number.isFinite(s.cardTop))scrollDelta($('card-'+current).getBoundingClientRect().top-s.cardTop);
 else restoreContentAnchor(canvas(),s.anchor,viewport(),scrollDelta);
 $(s.focus)?.focus({preventScroll:true});
}
function navigateView(destination,next=level,id=current,claim=selectedClaim,trigger=null){
 if(destination===view&&id===current&&next===level&&claim===selectedClaim)return;
 if(view==='map'&&trigger&&!trigger.closest('.map-sub'))trigger=$(mapCursor)||$('node-'+claim);
 finishReadingMotion();const saved=topicSnapshot();
 if(view==='map'){if(trigger){saved.mapAnchor=(!userScroll&&settledMapPositions.get(trigger.id))||captureMapAnchor(trigger);saved.current=id;saved.selectedClaim=claim;sourceFocus=null;saved.focus=trigger.id;saved.mapCursor=trigger.id;}lastMapSnapshot=saved;document.body.dataset.mapDeparture=JSON.stringify(saved.mapAnchor);}
 if(view==='topics'){saved.current=id;saved.focus='card-'+id;saved.cardTop=$('card-'+id).getBoundingClientRect().top;}
 if(view==='reading')topicReadingBookmark=saved;
 history.push(saved);current=id;selectedClaim=claim;sourceFocus=null;
 const targetY=saved.view==='map'&&saved.mapAnchor?viewport().top+saved.mapAnchor.screenFraction*viewport().height:saved.view==='topics'?saved.cardTop:saved.morph?viewport().top+saved.morph.screenFraction*viewport().height:viewport().top+24;
 transitionTopicView(()=>{
  view=destination;level=next;closeDrawer();$('map-source-note').hidden=true;sync();
  if(view==='map'){
   if(lastMapSnapshot?.current===id){document.querySelectorAll('.map-sub').forEach(el=>el.open=lastMapSnapshot.mapOpen.includes(el.id));sync();restoreMapAnchor(lastMapSnapshot.mapAnchor,{focus:false});}
   else{$('map-'+id).open=true;const el=claim?$('node-'+claim):$('map-'+id).querySelector('summary');mapCursor=el.id;restoreMapAnchor({elementId:el.id||null,topicId:id,claimId:claim,screenFraction:(targetY-viewport().top)/viewport().height},{focus:false});}
  }else if(view==='topics'){const card=$('card-'+id),r=card.getBoundingClientRect();scrollDelta(r.top-Math.max(viewport().top+16,Math.min(targetY,innerHeight-r.height-24)));}
  else{
   if(trigger&&claim){localFull.delete(id);sync();const el=next==='points'?$(claim).querySelector('[data-reader-part]'):$(id).querySelector('.reading-level:not([hidden]) [data-reader-part]');scrollDelta(el.getBoundingClientRect().top-Math.max(viewport().top+24,Math.min(targetY,innerHeight*.65)));}
   else if(topicReadingBookmark?.current===id&&topicReadingBookmark.morph)restoreMorphPosition(topicReadingBookmark.morph);
   else{const el=$(id).querySelector('.reading-level:not([hidden]) [data-reader-part]');scrollDelta(el.getBoundingClientRect().top-Math.max(viewport().top+24,Math.min(targetY,innerHeight*.45)));}
   rememberReadingPosition();$(id).focus({preventScroll:true});
  }
 });
}
switchLevel=function(next){
 if(next==='topics'){if(view!=='topics')navigateView('topics',level);return;}
 if(view!=='reading'){navigateView('reading',next);return;}
 finishTopicMotion();originalSwitchLevel(next);
};
showMap=function(){if(view!=='map')navigateView('map','points');};
go=function(id,next=level,claim=null,trigger=null){if(view!=='reading'){navigateView('reading',next==='topics'?'concise':next,id,claim,trigger);return;}finishReadingMotion();history.push(topicSnapshot());userScroll=false;closeDrawer();current=id;level=next==='topics'?'concise':next;selectedClaim=claim;sourceFocus=null;localFull.delete(id);sync();(claim&&next==='points'?$(claim):$(id)).scrollIntoView({block:'start',behavior:'instant'});$(id).focus({preventScroll:true});rememberReadingPosition();};
back=function(){const s=history.at(-1);if(s&&view!==s.view){finishReadingMotion();if(view==='map')lastMapSnapshot=topicSnapshot();history.pop();transitionTopicView(()=>restoreTopicSnapshot(s));return;}finishTopicMotion();originalBack();};
$('open-map').onclick=$('side-map').onclick=showMap;
$('back').onclick=back;
const originalMapDesign=setMapDesign,originalFoldMap=foldMap;
setMapDesign=function(next){finishReadingMotion();originalMapDesign(next);rememberMapPositions();};$('map-design-a').onclick=()=>setMapDesign('a');$('map-design-b').onclick=()=>setMapDesign('b');
foldMap=function(expand){finishReadingMotion();originalFoldMap(expand);rememberMapPositions();};
window.addEventListener('scroll',()=>{if(view==='map'&&userScroll&&!busy)rememberMapPositions();},{passive:true});
document.addEventListener('toggle',e=>{if(e.target.matches?.('#map-tree .map-sub'))rememberMapPositions();},true);

document.addEventListener('wheel',()=>finishTopicMotion('wheel'),{passive:true});document.addEventListener('touchstart',()=>finishTopicMotion('touch'),{passive:true});window.addEventListener('resize',()=>finishTopicMotion('resize'));
document.addEventListener('keydown',e=>{if(['Escape','ArrowDown','ArrowUp','PageDown','PageUp','Home','End'].includes(e.key))finishTopicMotion('keyboard');});
reducedMotion.addEventListener('change',()=>{if(reducedMotion.matches)finishTopicMotion('reduced-motion');});
document.addEventListener('change',e=>{if(e.target.id==='motion-speed'&&!motionDuration)finishTopicMotion('disabled');});
