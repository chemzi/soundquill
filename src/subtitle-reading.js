// Subtitle rows are a view of immutable parent sources, never new citation IDs.
export function protectedFileUrl(base,path,capability){
 if(!capability)return undefined;
 const url=new URL(path,base);url.searchParams.set('cap',capability);return url.href;
}

export function subtitleRows(segments,layout,{query='',previewAll=false}={}){
 const parents=query||previewAll?segments:segments.slice(0,600);
 const grouped=new Map();
 if(layout?.status==='ready')for(const cue of layout.cues||[]){
  const key=cue.parent_segment_id??cue.segment_id;
  if(!grouped.has(key))grouped.set(key,[]);
  grouped.get(key).push(cue);
 }
 return parents.flatMap((parent,index)=>{
  if(!parent.text.includes(query))return [];
  const characters=Array.from(parent.text);
  const candidate=grouped.get(parent.segment_id)||[];
  let next=0;
  const valid=candidate.length>0&&candidate.every(cue=>{
   const okay=cue.parent_index===index&&cue.start_char===next&&Number.isInteger(cue.end_char)&&
    cue.end_char>next&&cue.text===characters.slice(next,cue.end_char).join('');
   next=cue.end_char;return okay;
  })&&next===characters.length;
  const rows=valid?candidate:[parent];
  return rows.map((row,ordinal)=>({...row,parent,parent_index:index,
   row_id:valid?row.cue_id:parent.segment_id,anchor_id:ordinal===0?`source-cue-${index}`:undefined}));
 });
}
