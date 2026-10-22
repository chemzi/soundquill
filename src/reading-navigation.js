import {shortExcerpt,sourceTime} from './understanding-model.js';

// Project saved structure only. A fallback title is explicitly an excerpt, never
// a newly inferred chapter. Keep every point reachable, including the overview.
export function readingNavigation(model,knowledge){
 const overview=knowledge.overview?.id;
 return model.points.filter(point=>point.id!==overview).map(point=>{
  const nodes=knowledge.graph?.nodes.filter(node=>node.points.some(item=>item.id===point.id))||[];
  const node=nodes.sort((a,b)=>b.depth-a.depth)[0];
  const title=node?.title||(point.hasExplicitTitle?point.title:shortExcerpt(point.excerpt,28));
  const times=point.citations.map(c=>c.start).filter(Number.isFinite);
  const ends=point.citations.map(c=>Object.hasOwn(c.original,'source_locator')?c.original.source_locator?.end:c.original.end).filter(Number.isFinite);
  const start=times.length?Math.min(...times):null,end=ends.length?Math.max(...ends):null;
  return {...point,title,fallback:!node&&!point.hasExplicitTitle,timeLabel:start===null?'无可靠时间':`${sourceTime(start)}${end!==null&&end>start?'–'+sourceTime(end):''}`};
 });
}
