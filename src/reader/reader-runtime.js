const $=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const topicSeeds=data.topics,sourceUnits=data.source.units,topics=topicSeeds.map(t=>({...t}));
let appliedReading=null,sourceFocus=null,sourceSearchQuery='';
function sourceSearchHTML(){return sourceSearchQuery.trim()?sourceUnits.flatMap(u=>u.sentences.filter(s=>s.text.includes(sourceSearchQuery.trim())).map(s=>({u,s}))).slice(0,40).map(({u,s})=>`<button class="search-source-result" data-locate-sentence="${esc(s.id)}"><small>${esc(topic(u.topicId).title)}</small><span>${esc(s.text)}</span></button>`).join('')||'<p>没有匹配原句。试试更短的关键词。</p>':'<p>只搜索本机完整来源，不请求模型。最多显示40处；缩小关键词可继续定位。</p>';}

function evidenceWithActions(sentences,prefix='quote'){return sentences.map(s=>SQReading.evidenceHTML([s],prefix)+SQReading.evidenceActionHTML([s],data.source.canPlay)).join('');}
function locateLocalSentence(sourceId,sentenceId){
 const u=sourceUnits.find(u=>u.id===sourceId),sentence=u?.sentences.find(s=>s.id===sentenceId),t=topics.find(t=>t.sourceId===sourceId);if(!sentence||!t)return;
 go(t.id,'full');finishReadingMotion();finishTopicMotion();sourceFocus={sourceId,sentence};sync();
 const mark=$(t.id).querySelector('.source-selection');if(mark){mark.tabIndex=-1;mark.scrollIntoView({block:'center',behavior:'instant'});mark.focus({preventScroll:true});}rememberReadingPosition();
}
document.addEventListener('click',event=>{const button=event.target.closest('[data-play-sentence],[data-locate-sentence]');if(!button)return;
 const sid=button.dataset.playSentence||button.dataset.locateSentence,unit=sourceUnits.find(u=>u.sentences.some(s=>s.id===sid));if(!unit)return;
 if(button.dataset.playSentence){sendHost('listen',{sourceId:unit.id,sentenceId:sid});}
 else locateLocalSentence(unit.id,sid);
});
const topic=id=>appliedReading?.get(id)||topics.find(t=>t.id===id),roles=t=>t.roles.map(r=>`<span class="role" data-role="${esc(r)}" data-role-id="${esc(t.id+':'+r)}">${esc(r)}</span>`).join('');
const labels={full:'全文 · 完整来源，包含未选入关键句的内容',concise:'精简正文 · 忠实改写，不是原话',keys:'关键句 · 从完整来源逐字选取',points:'要点 · 模型归纳，不是原话',topics:'主题 · 同文档概览'};
let level='full',view='reading',current=topics[0].id,selectedClaim=null,quotes=new Set(),localFull=new Set(),history=[],drawerKind=null,busy=false;
const viewport=()=>({top:80,height:innerHeight-80}),canvas=()=>$(view==='reading'?'reader':view==='topics'?'overview':'map'),scrollDelta=d=>window.scrollBy({top:d,behavior:'instant'});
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
 $('timeline').innerHTML=topics.map(t=>`<button class="timeline" data-go="${t.id}" id="nav-${t.id}"><strong>${esc(t.title)}</strong><time>${t.time}</time></button>`).join('');
 $('mini').innerHTML=topics.map((t,i)=>`<span style="width:${Math.max(30,Math.min(100,t.full.length/40))}%"></span>`).join('');
 $('units').innerHTML=topics.map((t,i)=>`<section class="unit" id="${t.id}" data-reader-unit="${t.id}" data-source-id="${t.sourceId}" tabindex="-1"><div class="roles">${roles(t)}</div><header class="unit-head"><span class="number">${String(i+1).padStart(2,'0')}</span><h2>${esc(t.title)}</h2></header>
 <div class="morph-body"><div class="reading-level copy" data-representation="full"><small class="layer-origin">完整来源 · 保留原文；时间仅到原始段</small><p data-reader-part="source:${t.sourceId}">${esc(t.full)}</p></div>
 <div class="reading-level copy" data-representation="concise"><p data-reader-part="concise:${t.id}">${esc(t.concise)}</p></div>
 <div class="reading-level keys-list" data-representation="keys"><small class="layer-origin">来源原句选择 · 不是全文</small>${SQReading.keyExcerptsHTML(sourceUnits.find(u=>u.id===t.sourceId),t.keys.map(k=>k.id),data.source.canPlay)}</div>
 <div class="reading-level claim-list" data-representation="points">${t.claims.map(c=>`<article class="claim" id="${c.id}" data-claim-id="${c.id}"><h3>${esc(c.title)}</h3><p data-reader-part="claim:${c.id}">${esc(c.text)}</p>${SQReading.evidenceActionHTML(c.evidence,data.source.canPlay)}<button class="source-link" data-source="${t.id}" data-claim="${c.id}">核对来源原句 ↗</button></article>`).join('')}</div>
 </div><div class="unit-actions"><button id="quote-${t.id}" data-quote="${t.id}">展开段内引用</button><button id="full-${t.id}" data-full="${t.id}">原位读全文</button><button class="time" data-listen="${t.id}">${t.time} · 回听</button><button class="narrow-context" data-context="${t.id}">旁注 ↗</button></div><div class="evidence" id="evidence-${t.id}" hidden><div class="evidence-head"><span>引用原句 · 不等于完整原文</span><span>讲者表述 · 非外部核实</span></div><div class="evidence-quotes">${evidenceWithActions(SQReading.evidenceForTopic(t,null))}</div></div></section>`).join('');
 $('cards').innerHTML=data.groups.map(g=>`<section class="overview-group"><p class="group-label">${esc(g.title)} · ${esc(g.subtitle)}</p><div class="topic-grid">${g.topicIds.map(id=>{const t=topic(id);return `<button class="topic-card" id="card-${id}" data-card="${id}" data-reader-unit="${id}"><div class="card-top"><span>主题 ${String(topics.findIndex(x=>x.id===t.id)+1).padStart(2,'0')}</span><time>${t.time}</time></div><h2>${esc(t.title)}</h2><p data-reader-part="card:${id}">${esc(t.gist)}</p><div class="card-bottom"><span class="roles">${roles(t)}</span><b>↗</b></div></button>`}).join('')}</div></section>`).join('');
 $('map-tree').innerHTML=data.groups.map(g=>`<section class="map-branch" data-group-id="${g.id}"><h2 class="map-group">${esc(g.title)}<small>${esc(g.subtitle)}</small></h2>${g.topicIds.map(id=>{const t=topic(id);return `<details class="map-sub" id="map-${id}" data-reader-unit="${id}" data-tone="${topics.findIndex(x=>x.id===id)%6}" open><summary><span class="map-topic-index">主题 ${String(topics.findIndex(x=>x.id===id)+1).padStart(2,'0')}</span><b data-reader-part="map:${id}">${esc(t.title)}</b><time>${t.time}</time><span class="map-topic-count">${t.claims.length} 个要点 · 点击折叠 / 展开</span></summary><div class="map-claims">${t.claims.map(c=>`<div class="map-claim" data-claim-id="${c.id}"><button id="node-${c.id}" data-node="${id}" data-claim="${c.id}">${esc(c.title)}</button><button class="map-source" id="source-${c.id}" data-map-quote="${c.id}" aria-label="查看原句：${esc(c.title)}">原句</button></div>`).join('')}</div></details>`}).join('')}</section>`).join('');
 const o=data.orientation;$('conclusion-line').textContent=o.gist;$('orientation-body').innerHTML=[['核心问题',o.question],['视频讲什么',o.about],['讲者的主要观点',o.view],['值得关注',o.worth]].map(([h,p])=>`<div><h3>${h}</h3><p>${esc(p)}</p></div>`).join('')+'<button class="review-link" data-drawer="review">可选审读：哪些判断还需要依据 ↗</button>';
 sync();
}
function contextHTML(t){return (t.note?`<div class="at">此刻在读 · ${t.time}</div><div class="annotation"><h3>${esc(t.concept)}</h3><p>${esc(t.note)}</p>${t.evidence?`<p class="note-kind">${esc(t.evidence)}</p>`:''}</div>`:'')+(t.relation?`<div class="annotation"><h3>内容关系</h3><button data-go="${t.relation}">${esc(t.relationText)}<br>${topic(t.relation).time} ↗</button></div>`:'');}
function sync(){
 document.body.dataset.level=level;document.body.dataset.view=view;document.body.dataset.currentTopic=current;
 document.body.classList.toggle('topics-view',view==='topics');document.body.classList.toggle('map-view',view==='map');
 $('reader').hidden=view!=='reading';$('overview').hidden=view!=='topics';$('map').hidden=view!=='map';
 for(const seed of topics){const t=topic(seed.id),sourcePart=$(t.id).querySelector('[data-representation=full] p'),sourceHTML=SQReading.sourceHTML(t,selectedClaim,sourceFocus);if(sourcePart.innerHTML!==sourceHTML)sourcePart.innerHTML=sourceHTML;const evidence=$('evidence-'+t.id).querySelector('.evidence-quotes'),evidenceHTML=evidenceWithActions(SQReading.evidenceForTopic(t,selectedClaim));if(evidence.innerHTML!==evidenceHTML)evidence.innerHTML=evidenceHTML;const active=localFull.has(t.id)?'full':level;$(t.id).querySelectorAll('[data-representation]').forEach(el=>el.hidden=el.dataset.representation!==active);$('evidence-'+t.id).hidden=!quotes.has(t.id);$('quote-'+t.id).textContent=quotes.has(t.id)?'收起段内引用':'展开段内引用';$('quote-'+t.id).setAttribute('aria-expanded',quotes.has(t.id));$('full-'+t.id).hidden=level==='full';$('full-'+t.id).textContent=localFull.has(t.id)?'收回当前层':'原位读全文';$('full-'+t.id).setAttribute('aria-expanded',localFull.has(t.id));$('nav-'+t.id).setAttribute('aria-current',t.id===current);$('card-'+t.id).classList.toggle('current',t.id===current);}
 document.querySelectorAll('.switch [data-level]').forEach(el=>el.setAttribute('aria-pressed',view==='topics'?el.dataset.level==='topics':el.dataset.level===level));
 document.querySelectorAll('.claim').forEach(el=>el.classList.toggle('selected',el.id===selectedClaim));
 document.querySelectorAll('.map-claim').forEach(el=>el.classList.toggle('selected',el.dataset.claimId===selectedClaim));
 document.querySelectorAll('.map-sub>summary').forEach(el=>el.setAttribute('aria-current',el.parentElement.dataset.readerUnit===current));
 $('map-location').textContent='当前位置：'+topic(current).title+(selectedClaim?' · '+(topic(current).claims.find(c=>c.id===selectedClaim)?.title||''):'' )+($('map-'+current).open?'':'（已收起；展开可继续）');
 [...$('mini').children].forEach((el,i)=>el.classList.toggle('current',topics[i].id===current));
 $('layer-description').textContent=labels[level];$('point-tools').hidden=level!=='points';$('back').hidden=!history.length;$('back').textContent=history.at(-1)?.view==='topics'?'← 返回主题速览':history.at(-1)?.view==='map'?'← 返回要点导图':'← 返回原阅读位置';
 const t=topic(current),empty=!t.note&&!t.relation;$('context').innerHTML=contextHTML(t);$('context').hidden=empty||view!=='reading';document.body.classList.toggle('empty-context',empty&&view==='reading');$('progress').textContent=`${labels[level].split(' · ')[0]} · ${String(topics.findIndex(x=>x.id===t.id)+1).padStart(2,'0')} / ${topics.length}`;refreshMapQuote();
}
function snapshot(){return {level,view,current,selectedClaim,sourceFocus,quotes:[...quotes],localFull:[...localFull],anchor:capture(),focus:document.activeElement?.id,drawer:drawerKind,mapAnchor:view==='map'?captureMapAnchor():null,mapCursor,collapsedMapAnchor,mapOpen:[...document.querySelectorAll('.map-sub[open]')].map(el=>el.id)};}
function closeDrawer(focus=false){$('drawer').hidden=$('scrim').hidden=true;drawerKind=null;if(focus)$('open-review').focus({preventScroll:true});}
function restore(s){closeDrawer();sourceFocus=s.sourceFocus||null;level=s.level;view=s.view;current=s.current;selectedClaim=s.selectedClaim;mapCursor=s.mapCursor;collapsedMapAnchor=s.collapsedMapAnchor;quotes=new Set(s.quotes);localFull=new Set(s.localFull);document.querySelectorAll('.map-sub').forEach(el=>el.open=s.mapOpen.includes(el.id));if(view==='map'&&s.mapAnchor){sync();requestAnimationFrame(()=>restoreMapAnchor(s.mapAnchor));}else{preserve(s.anchor,()=>sync());requestAnimationFrame(()=>{if(s.drawer)openDrawer(s.drawer);$(s.focus)?.focus({preventScroll:true});});}}
function back(){finishReadingMotion();const s=history.pop();if(s)restore(s);}
function switchLevel(next){if(next==='topics')finishReadingMotion();if(next==='topics'){if(view==='topics')return;history.push(snapshot());const a=capture();if(a)current=a.unitId;view='topics';closeDrawer();sync();$('card-'+current).scrollIntoView({block:'center',behavior:'instant'});return;}
 const old=capture();if(view==='reading'&&old)current=old.unitId;
 if(view!=='reading'){history.push(snapshot());view='reading';level=next;sync();$(current).scrollIntoView({block:'start',behavior:'instant'});}else{animateReadingChange(()=>{level=next;sync();},old);}closeDrawer();
}
function showMap(){finishReadingMotion();if(view==='map')return;const a=capture();if(view==='reading'&&a)current=a.unitId;history.push(snapshot());view='map';level='points';closeDrawer();$('map-'+current).open=true;sync();$('map-'+current).scrollIntoView({block:'center',behavior:'instant'});}
function go(id,next=level,claim=null,trigger=null){finishReadingMotion();userScroll=false;const saved=snapshot();if(view==='topics'){saved.current=id;saved.focus='card-'+id;saved.anchor=captureContentAnchor(canvas(),viewport(),id);}else if(view==='map'&&trigger?.closest('.map-sub')){saved.mapAnchor=captureMapAnchor(trigger);saved.current=id;saved.selectedClaim=claim;sourceFocus=null;saved.focus=trigger.id;saved.mapCursor=trigger.id;mapCursor=trigger.id;}history.push(saved);closeDrawer();current=id;view='reading';level=next==='topics'?'concise':next;selectedClaim=claim;sourceFocus=null;localFull.delete(id);sync();busy=true;requestAnimationFrame(()=>{(claim&&next==='points'?$(claim):$(id)).scrollIntoView({block:'start',behavior:'instant'});$(id).focus({preventScroll:true});requestAnimationFrame(()=>{busy=false;rememberReadingPosition();});});}
function toggle(id,set){const a=captureContentAnchor($('reader'),viewport(),id);set.has(id)?set.delete(id):set.add(id);current=id;preserve(a,()=>sync());}
const descriptions={问题:'回应什么具体困惑。',概念:'需要说清楚的定义或区分。',观点:'讲者的判断，不等于事实认证。',依据:'文中论据；例子或援引数据不等于外部核实。',做法:'具体步骤、建议或操作原则。',条件:'来源明确支持的适用前提。'};
function openDrawer(kind){drawerKind=kind;$('drawer').hidden=$('scrim').hidden=false;let html='';
 if(kind==='search')html='<h2>搜索完整原文</h2><label>关键词<input id="source-search-query" value="'+esc(sourceSearchQuery)+'" placeholder="搜索原文…"></label><div id="source-search-results">'+sourceSearchHTML()+'</div>';
 else if(kind==='review')html='<h2>可选审读</h2><p>当前阅读任务不默认生成批判。可在原有问答中要求核对逻辑跳跃与证据缺口；视频未给出依据不表示现实不存在证据。</p><button data-host-question="review">打开问答与审读</button>';
 else if(kind==='type')html='<h2>排版与动效</h2><label for=motion-speed>动画演示速度</label><select id=motion-speed><option value=420>正常 · 420 ms</option><option value=2400>慢速审稿 · 2400 ms</option><option value=0>关闭动画</option></select><p>改写层只做段落形态过渡，不表示文字逐字对应。自动尊重系统减少动态效果设置。</p><label for="width">正文行宽</label><select id="width"><option value="">标准 · 900 px</option><option value="comfort">紧凑 · 800 px</option><option value="wide">宽舒展 · 1010 px</option></select><p>五层是阅读深度；六角色是内容类型；导图是要点结构的另一种展示。三者各自独立。</p>'+Object.entries(labels).map(([k,v])=>`<p><b>${esc(v)}</b></p>`).join('')+'<p>全文来自本地保存来源，不用引文拼接代替；尚未生成的层明确保留缺项。ASR 文字可能有识别错误，请回听核对。</p>'+Object.entries(descriptions).map(([k,v])=>`<div class="legend-row"><strong>${k}</strong><span>${v}</span></div>`).join('');
 else if(kind==='context')html='<h2>本段旁注</h2>'+contextHTML(topic(current));
 else html=(innerWidth<=1050?'<h2>阅读菜单</h2><div class="mobile-reading-actions"><button data-host-files>← 返回文件列表</button><button data-host-new>＋ 新建分析</button><button data-host-analysis>'+esc($('open-analysis')?.textContent||'分析进度')+'</button><button data-host-question>问答与历史</button><button data-map="true">要点导图</button><button data-drawer="type">排版与动效</button></div>':'<h2>主题与时间</h2>')+'<button data-drawer="search">搜索完整原文 ↗</button>'+$('timeline').innerHTML+'<button data-level="topics">展开主题速览 ↗</button>';
 $('drawer-content').innerHTML=html;if(kind==='type')$('width').value=document.body.classList.contains('wide')?'wide':document.body.classList.contains('comfort')?'comfort':'';$('close-drawer').focus({preventScroll:true});
}
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const d=b.dataset;if(d.level)switchLevel(d.level);else if(d.map)showMap();else if(d.card)go(d.card,'concise');else if(d.node)go(d.node,'points',d.claim,b);else if(d.source)go(d.source,'full',d.claim,b);else if(d.go)go(d.go);else if(d.quote)toggle(d.quote,quotes);else if(d.full)toggle(d.full,localFull);else if(d.drawer)openDrawer(d.drawer);else if(d.context){current=d.context;openDrawer('context');}else if(d.listen){const t=topic(d.listen),sentence=t.claims.find(c=>c.id===selectedClaim)?.evidence[0];sendHost('listen',{sourceId:t.sourceId,sentenceId:sentence?.id});}});
 $('open-map').onclick=$('side-map').onclick=showMap;$('map-to-list').onclick=()=>switchLevel('points');$('open-review').onclick=()=>openDrawer('review');$('open-type').onclick=()=>openDrawer('type');$('open-nav').onclick=()=>openDrawer('nav');$('close-drawer').onclick=$('scrim').onclick=()=>closeDrawer(true);$('back').onclick=back;
 document.addEventListener('change',e=>{if(e.target.id==='width'){const a=capture();preserve(a,()=>{document.body.classList.remove('wide','comfort');if(e.target.value)document.body.classList.add(e.target.value);});}});
 document.addEventListener('keydown',e=>{if(e.key==='Escape')closeDrawer(true);});
 let userScroll=false;document.addEventListener('wheel',()=>userScroll=true,{passive:true});document.addEventListener('touchmove',()=>userScroll=true,{passive:true});document.addEventListener('pointerdown',e=>{if(e.clientX>=document.documentElement.clientWidth)userScroll=true;});document.addEventListener('keydown',e=>{if(['ArrowDown','ArrowUp','PageDown','PageUp','Home','End',' '].includes(e.key))userScroll=true;}); let scrollFrame=null;window.addEventListener('scroll',()=>{if(!userScroll||busy||scrollFrame||view!=='reading')return;scrollFrame=requestAnimationFrame(()=>{scrollFrame=null;if(busy)return;const a=captureContentAnchor(canvas(),viewport());if(a&&a.unitId!==current){current=a.unitId;sync();}});},{passive:true});
 $('expand-map').onclick=()=>foldMap(true);$('collapse-map').onclick=()=>foldMap(false);
 render();

document.addEventListener('input',event=>{if(event.target.id==='source-search-query'){sourceSearchQuery=event.target.value;$('source-search-results').innerHTML=sourceSearchHTML();}});
