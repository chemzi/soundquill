// Display projection only. Never rewrites source IDs, response bytes or locators.
import {sourceTime} from './understanding-model.js';

export function buildSourceReferenceIndex(segments=[]){
 const index=new Map();
 for(const [position,segment] of segments.entries()){
  if(typeof segment?.segment_id!=='string'||index.has(segment.segment_id))continue;
  index.set(segment.segment_id,{ordinal:position+1,start:Number.isFinite(segment.start)&&segment.start>=0?segment.start:null});
 }
 return index;
}
export function sourceLocatorLabel(value,index=new Map()){
 const explicit=value&&typeof value==='object'&&Object.hasOwn(value,'source_locator');
 const locator=explicit?value.source_locator:value;
 const id=typeof locator==='string'?locator:locator?.segment_id;
 const known=index.get(id);
 // A supplied locator owns its timing, including an explicitly missing time.
 const start=explicit&&!id?null:typeof locator==='string'?known?.start:locator?.start;
 const time=sourceTime(start);
 if(time!==null)return `${time} 原文`;
 if(known)return `原文第${known.ordinal}段`;
 const match=typeof id==='string'&&/^seg(\d{6})$/.exec(id);
 return match?`原文片段${Number(match[1])}（来源待核）`:'原文片段';
}
export function sourceReferenceText(value,index=new Map()){
 return String(value??'').replace(/(?<![A-Za-z0-9_])seg\d{6}(?![A-Za-z0-9_])/g,id=>sourceLocatorLabel(id,index));
}
