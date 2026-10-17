import {inlineNodes,markdownBlocks} from './analysis-markdown.js';
import {pointAttribution} from './knowledge-model.js';

const scopes={full:'全文资料',opening:'开篇资料',partial:'部分内容',unknown:'范围未确认'};
const clean=value=>inlineNodes(value).map(node=>node.text).join('').replace(/\s+/g,' ').trim();
export function shortExcerpt(value,limit=112){
 const text=String(value??'').replace(/\s+/g,' ').trim();
 return text.length>limit?text.slice(0,limit)+'…':text;
}
export function sourceTime(value){
 if(!Number.isFinite(value)||value<0)return null;
 const seconds=Math.floor(value),hours=Math.floor(seconds/3600),minutes=Math.floor(seconds/60)%60;
 return hours?`${hours}:${String(minutes).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`:`${minutes}:${String(seconds%60).padStart(2,'0')}`;
}
function sourceModel(citation,index){
 if(!citation||typeof citation!=='object'||Array.isArray(citation))return null;
 // An explicit locator is authoritative. Never fall back to model-supplied time
 // when the caller provided a diagnostic source_locator without a valid time.
 const explicitLocator=Object.hasOwn(citation,'source_locator');
 const locator=explicitLocator?citation.source_locator:citation;
 const segmentId=typeof locator?.segment_id==='string'&&locator.segment_id.trim()?locator.segment_id:null;
 const start=(!explicitLocator||segmentId)&&Number.isFinite(locator?.start)&&locator.start>=0?locator.start:null;
 return {index,original:citation,quote:typeof citation.quote==='string'?citation.quote:'',segmentId,start,
  target:start??segmentId,timeLabel:sourceTime(start)};
}
function excerptBlock(block){
 if(block.type==='list')return block.items.map(clean).join('；');
 if(block.type==='table')return [...block.header,...block.rows.flat()].map(clean).join(' · ');
 return clean(block.text);
}

// This is a reading projection of existing results, not another analysis. The
// claim, uncertainty and citation objects remain unchanged and in source order.
export function buildUnderstandingModel(result,{scope='full',label}={}){
 const actualScope=Object.hasOwn(scopes,scope)?scope:'unknown';
 const points=(Array.isArray(result?.points)?result.points:[]).flatMap((point,index)=>{
  if(!point||typeof point.claim!=='string'||!point.claim.trim())return [];
  const blocks=markdownBlocks(point.claim),heading=blocks.find(block=>block.type==='heading');
  const content=blocks.find(block=>block.type!=='heading'&&block.type!=='code')||heading||blocks[0];
  const excerpt=content?excerptBlock(content):clean(point.claim);
  return [{id:`point-${index+1}`,index,number:index+1,claim:point.claim,attribution:pointAttribution(point.attribution),
   title:heading?clean(heading.text):`要点 ${index+1}`,hasExplicitTitle:!!heading,
   excerpt:shortExcerpt(excerpt),citations:(Array.isArray(point.citations)?point.citations:[]).map(sourceModel).filter(Boolean)}];
 });
 const explicitStructure=points.length>1&&points.every(point=>point.hasExplicitTitle);
 return {label:typeof label==='string'&&label.trim()?label:'内容概览',scope:actualScope,scopeLabel:scopes[actualScope],points,
  structureLabel:explicitStructure?'主题结构':'要点索引',explicitStructure,
  citationCount:points.reduce((count,point)=>count+point.citations.length,0),
  uncertainty:typeof result?.uncertainty==='string'?result.uncertainty:''};
}
