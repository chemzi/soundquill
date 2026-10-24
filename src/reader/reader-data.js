import {resolveSentences,projectTopic} from './reading-projection.js';
export function readingData(source,title){
 if(!source?.revision||!Array.isArray(source.units)||!source.units.length)throw Error('完整来源不可用');
 const format=n=>Number.isFinite(n)?`${Math.floor(n/60)}:${String(Math.floor(n%60)).padStart(2,'0')}`:null;
 const topics=source.units.map((u,i)=>{resolveSentences(u,u.sentences.map(s=>s.id));return {id:u.topicId,sourceId:u.id,full:u.full,title:`来源 ${i+1}`,time:Number.isFinite(u.start)?`${format(u.start)}–${format(u.end)}（原段）`:'无来源时码',concise:'',gist:'主题尚未生成，完整来源可读。',keys:[],claims:[],roles:[],note:null,relation:null};});
 return {source,title,topics,groups:[{id:'document',title:'来源与主题',subtitle:'按原始顺序',topicIds:topics.map(t=>t.id)}],orientation:{gist:'全篇定调尚未生成。',question:'',about:'',view:'',worth:''},audits:[]};
}
export function validateReaderTask(state,stage,source,unit,outline,sourceBasis=false){
 const v=state?.value;
 if(state?.status!=='ready'||!v)return false;
 const string=(v,max)=>typeof v==='string'&&v.trim().length>0&&v.length<=max;
 const ids=a=>Array.isArray(a)&&a.every(x=>typeof x==='string')&&new Set(a).size===a.length&&a.every(id=>unit.sentences.some(s=>s.id===id));
 if(stage==='outline')return string(v.title,100)&&string(v.revision,100)&&ids(v.conditionIds)&&Array.isArray(v.claims)&&v.claims.length<=12&&new Set(v.claims.map(c=>c?.id)).size===v.claims.length&&v.claims.every(c=>c&&typeof c.id==='string'&&c.parentId===unit.topicId&&string(c.title,180)&&ids(c.sentenceIds)&&c.sentenceIds.length>0);
 if(v.schema!=='reader-v1'||v.sourceRevision!==source.revision||v.sourceId!==unit.id||!ids(v.conditionIds))return false;
 if(stage==='concise'&&sourceBasis)return v.inputBasis==='source-v1'&&v.speakerId===unit.speakerId&&string(v.text,6000);
 if(!outline||v.skeletonRevision!==outline.revision||v.conditionIds.length!==outline.conditionIds.length||!outline.conditionIds.every(id=>v.conditionIds.includes(id)))return false;
 if(stage==='concise')return string(v.text,6000);
 if(stage!=='bundle'||v.speakerId!==unit.speakerId||!string(v.title,100)||!string(v.takeaway,1400)||!ids(v.excerptSentenceIds)||!Array.isArray(v.roles)||v.roles.length>2||new Set(v.roles).size!==v.roles.length||!v.roles.every(r=>['问题','概念','观点','依据','做法','条件'].includes(r))||!Array.isArray(v.claims)||v.claims.length!==outline.claims.length)return false;
 const expected=new Set(outline.claims.map(c=>c.id)),seen=new Set();
 return v.claims.every(c=>{if(!c||!expected.has(c.id)||seen.has(c.id)||c.parentId!==unit.topicId||!string(c.title,180)||!string(c.detail,1800)||!ids(c.sentenceIds)||!c.sentenceIds.length)return false;seen.add(c.id);return true;});
}
export function projectBundle(seed,unit,v){const projected=projectTopic(seed,unit,{sourceId:v.sourceId,topic:{text:v.title},takeaway:{text:v.takeaway},roles:v.roles,excerptSentenceIds:v.excerptSentenceIds,claims:v.claims});const conditions=resolveSentences(unit,v.conditionIds);return {...projected,concept:'条件 · 来源原句',note:conditions.slice(0,2).map(s=>s.text).join('\n'),evidence:conditions.length?'模型选取的适用前提，请结合全文核对。':null};}
