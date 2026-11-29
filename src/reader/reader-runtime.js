const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const topicSeeds=data.topics,sourceUnits=data.source.units,topics=topicSeeds.map(t=>({...t}));
const hasRecordedTimes=sourceUnits.some(unit=>unit.sentences.some(sentence=>Number.isFinite(sentence.timeStart)));
function layerTooltip(level){
 return level==='full'&&!hasRecordedTimes?bilingual('完整原文，按来源段落阅读','Complete source text, in its original sections'):tr(`reader.layers.${level}.tooltip`);
}
const unitPositions=new Map(topics.map((t,index)=>[t.id,index]));
const visualMode=matchMedia('(max-width: 959px)');
let appliedReading=null,sourceFocus=null,sourceSearchQuery='';
const readerIcon=id=>`<svg class="i" aria-hidden="true"><use href="#i-${id}"/></svg>`;
const padIndex=i=>String(i+1).padStart(2,'0');
function topicTitle(value){
 const index=unitPositions.get(value.id);
 return value.title===topicSeeds[index].title?bilingual(`来源 ${index+1}`,`Source ${index+1}`):value.title;
}
function topicTime(value){
 return value.time==='无来源时码'?bilingual('无来源时码','No source timestamp'):value.time.replace('（原段）',bilingual('（原段）',' (original)'));
}
function renderLabels(){
 document.querySelectorAll('[data-i18n]').forEach(el=>{el.textContent=tr(el.dataset.i18n);});
 document.querySelectorAll('[data-i18n-attr]').forEach(el=>{
  for(const attr of el.dataset.i18nAttr.split(';')){
   const [name,key]=attr.split(':');el.setAttribute(name,tr(key));
  }
 });
 for(const button of document.querySelectorAll('.switch button')){
  button.title=layerTooltip(button.dataset.level);
  const label=document.createTextNode(layerLabel(button.dataset.level));
  const dot=document.createElement('span');dot.className='pending-dot';dot.hidden=true;dot.setAttribute('aria-hidden','true');
  button.replaceChildren(label,dot);
 }
 document.title=`${tr('app.name')} · ${data.title}`;
}
function findSourceMatches(query){
 const needle=query.trim().toLocaleLowerCase();
 if(!needle)return [];
 return sourceUnits.flatMap(u=>u.sentences.filter(s=>s.text.toLocaleLowerCase().includes(needle)).map(s=>({u,s})));
}
function searchResultsHTML(matches){
 return matches.slice(0,40).map(({u,s})=>`<button class="search-source-result" data-locate-sentence="${esc(s.id)}"><small>${esc(topicTitle(topic(u.topicId)))}</small><span>${esc(s.text)}</span></button>`).join('')||`<p>${esc(tr('reader.searchNone'))}</p>`;
}
function sourceSearchHTML(){
 return sourceSearchQuery.trim()?searchResultsHTML(findSourceMatches(sourceSearchQuery)):`<p>${bilingual('搜索本机完整来源。最多显示前 40 项。','Search the complete local source. Shows the first 40 matches.')}</p>`;
}
let inlineMatches=[],inlineMatchIndex=-1;
function updateInlineSearch(){
 const query=$('source-search').value.trim();
 inlineMatches=findSourceMatches(query);
 inlineMatchIndex=-1;
 $('search-status').hidden=$('inline-search-results').hidden=!query;
 $('timeline').hidden=Boolean(query);
 $('search-count').textContent=query?tr('reader.searchResults',{count:inlineMatches.length}):'';
 $('inline-search-results').innerHTML=query?searchResultsHTML(inlineMatches):'';
}
function updateOutline(visible){
 const anchor=capture();
 preserve(anchor,()=>{
  document.body.classList.toggle('nav-collapsed',!visualMode.matches&&!visible);
  document.body.classList.toggle('nav-open',visualMode.matches&&visible);
  $('open-nav').setAttribute('aria-expanded',visible);
 });
}
function focusOutlineSearch(){
 if(view==='map'){openDrawer('search');return;}
 updateOutline(true);$('source-search').focus({preventScroll:true});
}

function evidenceWithActions(sentences,prefix='quote'){return sentences.map(s=>SQReading.evidenceHTML([s],prefix)+SQReading.evidenceActionHTML([s],data.source.canPlay,bilingual)).join('');}
function locateLocalSentence(sourceId,sentenceId,{focus=true}={}){
 const u=sourceUnits.find(u=>u.id===sourceId),sentence=u?.sentences.find(s=>s.id===sentenceId),t=topics.find(t=>t.sourceId===sourceId);if(!sentence||!t)return;
 go(t.id,'full');finishReadingMotion();finishTopicMotion();sourceFocus={sourceId,sentence};sync();
 const mark=$(t.id).querySelector('.source-selection');if(mark){mark.tabIndex=-1;mark.scrollIntoView({block:'center',behavior:'instant'});if(focus)mark.focus({preventScroll:true});}rememberReadingPosition();
}
document.addEventListener('click',event=>{const button=event.target.closest('[data-play-sentence],[data-locate-sentence]');if(!button)return;
 const sid=button.dataset.playSentence||button.dataset.locateSentence,unit=sourceUnits.find(u=>u.sentences.some(s=>s.id===sid));if(!unit)return;
 if(button.dataset.playSentence){sendHost('listen',{sourceId:unit.id,sentenceId:sid});}
 else locateLocalSentence(unit.id,sid);
});
const roleNames={问题:'Question',概念:'Concept',观点:'Viewpoint',依据:'Evidence',做法:'Actions',条件:'Conditions'};
const topic=id=>appliedReading?.get(id)||topics[unitPositions.get(id)],roles=t=>t.roles.map(r=>`<span class="role" data-role="${esc(r)}" data-role-id="${esc(t.id+':'+r)}">${esc(bilingual(r,roleNames[r]||r))}</span>`).join('');
const layerLabel=repr=>tr(`reader.layers.${repr}.label`);
let level='full',view='reading',current=topics[0].id,selectedClaim=null,quotes=new Set(),localFull=new Set(),history=[],drawerKind=null,drawerReturn=null,busy=false;
const viewport=()=>{const top=document.querySelector('header.bar').getBoundingClientRect().height+24;return {top,height:innerHeight-top};};
const canvas=()=>$(view==='reading'?'reader':view==='topics'?'overview':'map'),scrollDelta=d=>window.scrollBy({top:d,behavior:'instant'});
const capture=()=>captureContentAnchor(canvas(),viewport(),current);
let mapCursor=null,collapsedMapAnchor=null;
function captureMapAnchor(target=null){
 const active=document.activeElement;
 const el=target||(active?.closest('.map-sub')?active:null)||$(mapCursor)||$('map-'+current)?.querySelector('summary');
 if(!el?.getClientRects().length)return null;
 const unit=el.closest('.map-sub');if(!unit)return null;const rect=el.getBoundingClientRect(),v=viewport();
 return {elementId:el.id||null,topicId:unit.dataset.readerUnit,claimId:el.dataset.claim||null,screenFraction:(rect.top-v.top)/v.height};
}
function restoreMapAnchor(anchor,{summary=false,focus=true}={}){
 if(!anchor)return;
 const unit=$('map-'+anchor.topicId),candidate=summary?null:$(anchor.elementId);
 const el=candidate?.getClientRects().length?candidate:unit?.querySelector('summary');
 if(!el)return;
 const v=viewport(),rect=el.getBoundingClientRect();
 const targetY=Math.max(v.top+8,Math.min(v.top+anchor.screenFraction*v.height,innerHeight-rect.height-16));
 scrollDelta(rect.top-targetY);if(focus)el.focus({preventScroll:true});
}
function foldMap(expand){
 const anchor=expand?(collapsedMapAnchor||captureMapAnchor()):captureMapAnchor();
 if(!expand)collapsedMapAnchor=anchor;
 if(anchor){current=anchor.topicId;selectedClaim=anchor.claimId||selectedClaim;if(anchor.elementId)mapCursor=anchor.elementId;}
 document.querySelectorAll('.map-sub').forEach(el=>el.open=expand);sync();
 restoreMapAnchor(anchor,{summary:!expand});
 if(expand)collapsedMapAnchor=null;
}
function preserve(anchor,fn){userScroll=false;busy=true;fn();requestAnimationFrame(()=>{const measured=restoreContentAnchor(canvas(),anchor,viewport(),scrollDelta);document.body.dataset.anchorPrecision=measured?.precision||'none';requestAnimationFrame(()=>{busy=false;rememberReadingPosition();});});}
function render(){
 $('timeline').innerHTML=topics.map((t,i)=>`<li><button class="timeline toc-item" data-go="${t.id}" id="nav-${t.id}"><span class="toc-idx">${padIndex(i)}</span><strong class="toc-title">${esc(topicTitle(t))}</strong><span class="status-dot" aria-hidden="true"></span></button></li>`).join('');
 $('units').innerHTML=topics.map((t,i)=>`<section class="unit" id="${t.id}" data-reader-unit="${t.id}" data-source-id="${t.sourceId}" tabindex="-1">
  <div class="roles">${roles(t)}</div>
  <h2 class="unit-head"><span class="number idx">${padIndex(i)}</span><span class="title">${esc(topicTitle(t))}</span></h2>
  <div class="morph-body">
   <div class="reading-level copy prose" data-representation="full"><p data-reader-part="source:${t.sourceId}">${esc(t.full)}</p></div>
   <div class="reading-level copy prose" data-representation="concise"><p data-reader-part="concise:${t.id}">${esc(t.concise)}</p></div>
   <div class="reading-level keys-list" data-representation="keys">${SQReading.keyExcerptsHTML(sourceUnits[i],t.keys.map(k=>k.id),data.source.canPlay,bilingual)}</div>
   <div class="reading-level claim-list points-list" data-representation="points">${t.claims.map(c=>`<article class="claim point" id="${c.id}" data-claim-id="${c.id}">
    <div class="point-body"><h3 class="point-claim">${esc(c.title)}</h3><p class="point-explain" data-reader-part="claim:${c.id}">${esc(c.text)}</p><div class="point-cites">${SQReading.evidenceActionHTML(c.evidence,data.source.canPlay,bilingual)}<button class="source-link" data-source="${t.id}" data-claim="${c.id}">${esc(bilingual('核对来源原句','Check source wording'))} ↗</button></div></div>
   </article>`).join('')}</div>
  </div>
  <div class="unit-actions">
   <button class="link-btn" id="quote-${t.id}" data-quote="${t.id}" aria-controls="evidence-${t.id}"></button>
   <button class="link-btn" id="full-${t.id}" data-full="${t.id}"></button>
   <button class="ts time" data-listen="${t.id}">${esc(tr('reader.playFrom',{time:topicTime(t)}))}</button>
   <button class="link-btn narrow-context" data-context="${t.id}">${esc(bilingual('旁注','Notes'))} ↗</button>
  </div>
  <div class="evidence" id="evidence-${t.id}" hidden>
   <div class="evidence-head"><span>${esc(bilingual('引用原句 · 节选','Verbatim excerpts'))}</span><span>${esc(bilingual('讲者表述 · 供核对','Speaker’s words · check in context'))}</span></div>
   <div class="evidence-quotes">${evidenceWithActions(SQReading.evidenceForTopic(t,null))}</div>
  </div>
 </section>`).join('');
 $('cards').innerHTML=topics.map((t,i)=>`<button class="topic-card" id="card-${t.id}" data-card="${t.id}" data-reader-unit="${t.id}" data-tone="${i%6}">
  <span class="idx">${padIndex(i)}</span>
  <h2>${esc(topicTitle(t))}</h2>
  <p data-reader-part="card:${t.id}">${esc(t.gist===topicSeeds[i].gist?bilingual('主题尚未生成，完整来源可读。','Topics are pending. The complete source is ready.'):t.gist)}</p>
  <span class="meta">${esc(topicTime(t))}</span><span class="roles">${roles(t)}</span>
 </button>`).join('');
 $('map-tree').innerHTML=data.groups.map(g=>`<section class="map-branch" data-group-id="${g.id}"><h2 class="map-group">${esc(bilingual('来源与要点','Source and key points'))}</h2>${g.topicIds.map(id=>{const t=topic(id),i=unitPositions.get(id);return `<details class="map-sub" id="map-${id}" data-reader-unit="${id}" data-tone="${i%6}" open><summary class="node topic"><span class="map-topic-index">${padIndex(i)}</span><b data-reader-part="map:${id}">${esc(topicTitle(t))}</b><span class="map-topic-count">${esc(bilingual(`${t.claims.length} 个要点`,`${t.claims.length} ${t.claims.length===1?'point':'points'}`))}</span></summary><div class="map-claims">${t.claims.map(c=>`<div class="map-claim" data-claim-id="${c.id}"><button class="node claim-node" id="node-${c.id}" data-node="${id}" data-claim="${c.id}">${esc(c.title)}</button><button class="link-btn map-source" id="source-${c.id}" data-map-quote="${c.id}" aria-label="${esc(bilingual('查看原句：','View quote: ')+c.title)}">${esc(bilingual('原句','Quote'))}</button></div>`).join('')}</div></details>`}).join('')}</section>`).join('');
 const o=data.orientation;
 $('conclusion-line').textContent=o.gist;
 $('orientation-body').innerHTML=[['domain',o.domain],['question',o.question],['arc',o.about],['view',o.view],['evidence',o.worth]].map(([key,value])=>`<dt>${esc(tr('reader.orientation.'+key))}</dt><dd>${esc(value)}</dd>`).join('');
 $('doc-meta').textContent=tr('reader.sections',{count:topics.length});
 $('overview-count').textContent=tr('reader.sections',{count:topics.length});
 $('reader-source-note').textContent=data.source.sourceType==='asr'
  ?bilingual('本地转写。可回听原声核对识别与引用。','Transcribed locally. Play the source to check recognition and quotes.')
  :bilingual('全文保留完整来源；时间沿用来源记录。','Full text preserves the complete local source and its original timestamps.');
 sync();
}
function contextHTML(t){
 const note=t.note?`<div class="at">${esc(topicTime(t))}</div><section class="annotation"><h3>${esc(bilingual('条件 · 来源原句','Conditions · verbatim source'))}</h3><p>${esc(t.note)}</p><p class="note-kind">${esc(bilingual('模型选取的适用前提，请结合全文核对。','Conditions selected by AI. Check them against the complete source.'))}</p></section>`:'';
 const relation=t.relation?`<section class="annotation"><h3>${esc(bilingual('内容关系','Related section'))}</h3><button data-go="${t.relation}">${esc(t.relationText)}<br>${esc(topicTime(topic(t.relation)))} ↗</button></section>`:'';
 return note+relation;
}
function sync(){
 document.body.dataset.level=view==='map'?'topics':level;
 document.body.dataset.view=view;
 document.body.dataset.currentTopic=current;
 document.body.classList.toggle('topics-view',view==='topics');
 document.body.classList.toggle('map-view',view==='map');
 $('reader').hidden=view!=='reading';
 $('overview').hidden=view!=='topics';
 $('map').hidden=view!=='map';
 for(const seed of topics){
  const t=topic(seed.id),unit=$(t.id);
  const sourcePart=unit.querySelector('[data-representation=full] p');
  const sourceHTML=SQReading.sourceHTML(t,selectedClaim,sourceFocus);
  if(sourcePart.innerHTML!==sourceHTML)sourcePart.innerHTML=sourceHTML;
  const evidence=$('evidence-'+t.id).querySelector('.evidence-quotes');
  const evidenceHTML=evidenceWithActions(SQReading.evidenceForTopic(t,selectedClaim));
  if(evidence.innerHTML!==evidenceHTML)evidence.innerHTML=evidenceHTML;
  const active=localFull.has(t.id)?'full':level;
  unit.querySelectorAll('[data-representation]').forEach(el=>el.hidden=el.dataset.representation!==active);
  $('evidence-'+t.id).hidden=!quotes.has(t.id);
  $('quote-'+t.id).textContent=quotes.has(t.id)?bilingual('收起段内引用','Hide quotes'):bilingual('展开段内引用','Show quotes');
  $('quote-'+t.id).setAttribute('aria-expanded',quotes.has(t.id));
  $('full-'+t.id).hidden=level==='full';
  $('full-'+t.id).textContent=localFull.has(t.id)?bilingual('收回当前层','Return to this layer'):bilingual('原位读全文','Show full text here');
  $('full-'+t.id).setAttribute('aria-expanded',localFull.has(t.id));
  $('nav-'+t.id).setAttribute('aria-current',t.id===current);
  $('card-'+t.id).classList.toggle('current',t.id===current);
 }
 const selectedLayer=view==='map'?'topics':view==='reading'?level:null;
 document.querySelectorAll('.switch [data-level]').forEach(el=>{
  const selected=el.dataset.level===selectedLayer;
  el.setAttribute('aria-selected',selected);
  el.tabIndex=selected||(!selectedLayer&&el.dataset.level==='full')?0:-1;
 });
 document.querySelectorAll('.claim').forEach(el=>el.classList.toggle('selected',el.id===selectedClaim));
 document.querySelectorAll('.map-claim').forEach(el=>el.classList.toggle('selected',el.dataset.claimId===selectedClaim));
 document.querySelectorAll('.map-sub>summary').forEach(el=>el.setAttribute('aria-current',el.parentElement.dataset.readerUnit===current));
 $('map-location').textContent=tr('reader.map.location')+' · '+topicTitle(topic(current));
 const index=unitPositions.get(current);
 $('mini-text').textContent=`${index+1} / ${topics.length}`;
 const read=`${100*(index+1)/topics.length}%`;
 $('mini').style.setProperty('--read',read);
 $('progress').style.setProperty('--read',read);
 $('layer-description').textContent=layerTooltip(level);
 $('point-tools').hidden=level!=='points';
 $('back').hidden=!history.length;
 $('back').textContent=history.at(-1)?.view==='topics'?'← '+tr('reader.overview'):history.at(-1)?.view==='map'?'← '+layerLabel('topics'):bilingual('← 返回原阅读位置','← Back to reading position');
 const t=topic(current);
 $('context').innerHTML=contextHTML(t);
 $('context').hidden=(!t.note&&!t.relation)||view!=='reading';
 refreshMapQuote();
}
function snapshot(){return {level,view,current,selectedClaim,sourceFocus,quotes:[...quotes],localFull:[...localFull],anchor:capture(),focus:document.activeElement?.id,drawer:drawerKind,mapAnchor:view==='map'?captureMapAnchor():null,mapCursor,collapsedMapAnchor,mapOpen:[...document.querySelectorAll('.map-sub[open]')].map(el=>el.id)};}
function closeDrawer(focus=false){
 if(!drawerKind)return;
 const drawer=$('drawer');drawer.hidden=drawer.inert=$('scrim').hidden=true;drawer.classList.remove('open');
 drawerKind=null;
 if(focus)(drawerReturn?.getClientRects().length?drawerReturn:$('open-more'))?.focus({preventScroll:true});
 drawerReturn=null;
}
function restore(s){closeDrawer();sourceFocus=s.sourceFocus||null;level=s.level;view=s.view;current=s.current;selectedClaim=s.selectedClaim;mapCursor=s.mapCursor;collapsedMapAnchor=s.collapsedMapAnchor;quotes=new Set(s.quotes);localFull=new Set(s.localFull);document.querySelectorAll('.map-sub').forEach(el=>el.open=s.mapOpen.includes(el.id));if(view==='map'&&s.mapAnchor){sync();requestAnimationFrame(()=>restoreMapAnchor(s.mapAnchor));}else{preserve(s.anchor,()=>sync());requestAnimationFrame(()=>{if(s.drawer)openDrawer(s.drawer);$(s.focus)?.focus({preventScroll:true});});}}
function back(){finishReadingMotion();const s=history.pop();if(s)restore(s);}
function switchLevel(next){if(next==='topics')finishReadingMotion();if(next==='topics'){if(view==='topics')return;history.push(snapshot());const a=capture();if(a)current=a.unitId;view='topics';closeDrawer();sync();$('card-'+current).scrollIntoView({block:'center',behavior:'instant'});return;}
 const old=capture();if(view==='reading'&&old)current=old.unitId;
 if(view!=='reading'){history.push(snapshot());view='reading';level=next;sync();$(current).scrollIntoView({block:'start',behavior:'instant'});}else{animateReadingChange(()=>{level=next;sync();},old);}closeDrawer();
}
function showMap(){finishReadingMotion();if(view==='map')return;const a=capture();if(view==='reading'&&a)current=a.unitId;history.push(snapshot());view='map';level='points';closeDrawer();$('map-'+current).open=true;sync();$('map-'+current).scrollIntoView({block:'center',behavior:'instant'});}
function go(id,next=level,claim=null,trigger=null){finishReadingMotion();userScroll=false;const saved=snapshot();if(view==='topics'){saved.current=id;saved.focus='card-'+id;saved.anchor=captureContentAnchor(canvas(),viewport(),id);}else if(view==='map'&&trigger?.closest('.map-sub')){saved.mapAnchor=captureMapAnchor(trigger);saved.current=id;saved.selectedClaim=claim;sourceFocus=null;saved.focus=trigger.id;saved.mapCursor=trigger.id;mapCursor=trigger.id;}history.push(saved);closeDrawer();current=id;view='reading';level=next==='topics'?'concise':next;selectedClaim=claim;sourceFocus=null;localFull.delete(id);sync();busy=true;requestAnimationFrame(()=>{(claim&&next==='points'?$(claim):$(id)).scrollIntoView({block:'start',behavior:'instant'});$(id).focus({preventScroll:true});requestAnimationFrame(()=>{busy=false;rememberReadingPosition();});});}
function toggle(id,set){const a=captureContentAnchor($('reader'),viewport(),id);set.has(id)?set.delete(id):set.add(id);current=id;preserve(a,()=>sync());}
function openDrawer(kind){
 if(!drawerKind)drawerReturn=document.activeElement;
 drawerKind=kind;
 const titles={search:tr('reader.searchSource'),review:bilingual('可选审读','Review'),context:bilingual('本段旁注','Section notes'),info:tr('fileInfo.title')};
 $('drawer-title').textContent=titles[kind];
 const bodies={
  search:()=>`<input type="search" id="source-search-query" aria-label="${esc(titles.search)}" value="${esc(sourceSearchQuery)}" placeholder="${esc(titles.search)}"><div id="source-search-results">${sourceSearchHTML()}</div>`,
  review:()=>`<p>${esc(bilingual('在问答中核对逻辑跳跃与证据缺口。','Ask about gaps in logic or evidence.'))}</p><button class="btn" data-drawer-ask>${esc(tr('reader.ask'))}</button>`,
  context:()=>contextHTML(topic(current)),
  info:()=>`<dl class="info-list"><dt>${esc(tr('fileInfo.name'))}</dt><dd>${esc(data.title)}</dd><dt>${esc(tr('fileInfo.characters'))}</dt><dd>${sourceUnits.reduce((total,u)=>total+[...u.full].length,0).toLocaleString(getLocale())}</dd><dt>${esc(tr('reader.outline'))}</dt><dd>${esc(tr('reader.sections',{count:sourceUnits.length}))}</dd></dl>`,
 };
 const drawer=$('drawer');
 $('drawer-content').innerHTML=bodies[kind]();
 $('scrim').hidden=false;
 drawer.hidden=drawer.inert=false;
 drawer.classList.add('open');
 $(kind==='search'?'source-search-query':'close-drawer').focus({preventScroll:true});
}
function selectReadingLayer(next){
 if(next==='topics')showMap();
 else switchLevel(next);
}
document.addEventListener('click',e=>{
 const button=e.target.closest('button');
 if(!button)return;
 const d=button.dataset;
 if(d.level)selectReadingLayer(d.level);
 else if(d.card)go(d.card,'concise');
 else if(d.node)go(d.node,'points',d.claim,button);
 else if(d.source)go(d.source,'full',d.claim,button);
 else if(d.go){go(d.go);if(visualMode.matches)updateOutline(false);}
 else if(d.quote)toggle(d.quote,quotes);
 else if(d.full)toggle(d.full,localFull);
 else if(d.context){current=d.context;openDrawer('context');}
 else if(d.listen){const t=topic(d.listen),sentence=t.claims.find(c=>c.id===selectedClaim)?.evidence[0];sendHost('listen',{sourceId:t.sourceId,sentenceId:sentence?.id});}
 else if('drawerAsk' in d){closeDrawer(true);sendHost('tools');}
});
$('open-map').onclick=$('side-map').onclick=showMap;
$('map-to-list').onclick=()=>switchLevel('points');
$('open-review').onclick=()=>openDrawer('review');
$('open-overview').onclick=()=>switchLevel('topics');
$('open-nav').onclick=()=>{
 const mapWasOpen=view==='map';if(mapWasOpen)switchLevel('points');
 updateOutline($('open-nav').getAttribute('aria-expanded')!=='true'||mapWasOpen);
};
$('close-drawer').onclick=$('scrim').onclick=()=>closeDrawer(true);
$('back').onclick=back;
$('toggle-explain').onchange=e=>preserve(capture(),()=>document.body.classList.toggle('hide-explanations',!e.target.checked));
$('search-clear').onclick=()=>{$('source-search').value='';updateInlineSearch();$('source-search').focus({preventScroll:true});};
visualMode.addEventListener('change',()=>updateOutline(!visualMode.matches));
$('open-nav').setAttribute('aria-expanded',!visualMode.matches);
let userScroll=false;
document.addEventListener('wheel',()=>userScroll=true,{passive:true});
document.addEventListener('touchmove',()=>userScroll=true,{passive:true});
document.addEventListener('pointerdown',e=>{if(e.clientX>=document.documentElement.clientWidth)userScroll=true;});
document.addEventListener('keydown',e=>{if(['ArrowDown','ArrowUp','PageDown','PageUp','Home','End',' '].includes(e.key))userScroll=true;});
let scrollFrame=null;
window.addEventListener('scroll',()=>{
 if(!userScroll||busy||scrollFrame||view!=='reading')return;
 scrollFrame=requestAnimationFrame(()=>{
  scrollFrame=null;
  if(busy)return;
  const anchor=captureContentAnchor(canvas(),viewport());
  if(anchor&&anchor.unitId!==current){current=anchor.unitId;sync();}
 });
},{passive:true});
$('expand-map').onclick=()=>foldMap(true);
$('collapse-map').onclick=()=>foldMap(false);
renderLabels();
render();

document.addEventListener('input',e=>{
 if(e.target.id==='source-search')updateInlineSearch();
 else if(e.target.id==='source-search-query'){sourceSearchQuery=e.target.value;$('source-search-results').innerHTML=sourceSearchHTML();}
});
$('source-search').addEventListener('keydown',e=>{
 if(e.key!=='Enter'||!inlineMatches.length)return;
 e.preventDefault();
 inlineMatchIndex=(inlineMatchIndex+1)%Math.min(40,inlineMatches.length);
 const {u,s}=inlineMatches[inlineMatchIndex];
 locateLocalSentence(u.id,s.id,{focus:false});
 $('source-search').focus({preventScroll:true});
 const hit=$('inline-search-results').children[inlineMatchIndex];
 $('inline-search-results').querySelector('[aria-current]')?.removeAttribute('aria-current');
 hit.setAttribute('aria-current','true');
});
