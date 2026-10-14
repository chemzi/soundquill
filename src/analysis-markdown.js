// Deliberately small Markdown subset. Unsupported syntax remains text.
// Parsing never produces HTML, images, scripts, or an executable URL.
export function safeLink(value){
 if(typeof value!=='string'||/[\u0000-\u0020\u007f]/.test(value))return null;
 try{const url=new URL(value);return ['https:','http:'].includes(url.protocol)&&!url.username&&!url.password?url.href:null;}catch{return null;}
}

export function inlineNodes(value){
 const text=String(value??'');
 const pattern=/(`+)([^`]*?)\1|\*\*([^\n]+?)\*\*|\*([^*\n]+?)\*|\[([^\]\n]+)\]\(([^)\n]*)\)/g;
 const nodes=[];let end=0,match;
 while((match=pattern.exec(text))){
  if(match.index>end)nodes.push({type:'text',text:text.slice(end,match.index)});
  if(match[1])nodes.push({type:'code',text:match[2]});
  else if(match[3])nodes.push({type:'strong',text:match[3]});
  else if(match[4])nodes.push({type:'em',text:match[4]});
  else{const href=safeLink(match[6]);nodes.push(href?{type:'link',text:match[5],href}:{type:'text',text:match[5]});}
  end=pattern.lastIndex;
 }
 if(end<text.length)nodes.push({type:'text',text:text.slice(end)});
 return nodes;
}

function cells(line){
 let value=line.trim();if(value.startsWith('|'))value=value.slice(1);if(value.endsWith('|')&&!value.endsWith('\\|'))value=value.slice(0,-1);
 const result=[];let cell='',escaped=false,inCode=false;
 for(const char of value){
  if(escaped){cell+=char;escaped=false;continue;}
  if(char==='\\'){escaped=true;continue;}
  if(char==='`')inCode=!inCode;
  if(char==='|'&&!inCode){result.push(cell.trim());cell='';}else cell+=char;
 }
 if(escaped)cell+='\\';result.push(cell.trim());return result;
}
const listItem=line=>line.match(/^\s{0,3}([-+*]|\d+[.)])\s+(.+)$/);
const heading=line=>line.match(/^(#{1,6})\s+(.+?)(?:\s+#+)?$/);
function tableAt(lines,index){
 if(!lines[index]?.includes('|')||!lines[index+1]?.includes('|'))return null;
 const header=cells(lines[index]),separators=cells(lines[index+1]);
 if(header.length<2||header.length!==separators.length||!separators.every(v=>/^:?-{3,}:?$/.test(v)))return null;
 return {header,align:separators.map(v=>v.startsWith(':')&&v.endsWith(':')?'center':v.endsWith(':')?'right':'left')};
}
export function markdownBlocks(value){
 const lines=String(value??'').replace(/\r\n?/g,'\n').split('\n'),blocks=[];let i=0;
 while(i<lines.length){
  if(!lines[i].trim()){i++;continue;}
  const fence=lines[i].match(/^\s*(`{3,}|~{3,})[^`~]*$/);
  if(fence){const marker=fence[1][0],length=fence[1].length,body=[];i++;while(i<lines.length&&!new RegExp('^\\s*'+marker+'{'+length+',}\\s*$').test(lines[i]))body.push(lines[i++]);if(i<lines.length)i++;blocks.push({type:'code',text:body.join('\n')});continue;}
  const title=heading(lines[i]);if(title){blocks.push({type:'heading',level:Math.min(6,title[1].length+2),text:title[2]});i++;continue;}
  const table=tableAt(lines,i);
  if(table){i+=2;const rows=[];while(i<lines.length&&lines[i].trim()&&lines[i].includes('|')){const row=cells(lines[i]);if(row.length>table.header.length)break;rows.push(Array.from({length:table.header.length},(_,j)=>row[j]??''));i++;}blocks.push({type:'table',...table,rows});continue;}
  const first=listItem(lines[i]);
  if(first){const ordered=/^\d/.test(first[1]),items=[],start=ordered?parseInt(first[1],10):undefined;while(i<lines.length){const item=listItem(lines[i]);if(!item||/^\d/.test(item[1])!==ordered)break;items.push(item[2]);i++;}blocks.push({type:'list',ordered,start,items});continue;}
  const paragraph=[];do{paragraph.push(lines[i++]);}while(i<lines.length&&lines[i].trim()&&!heading(lines[i])&&!listItem(lines[i])&&!tableAt(lines,i)&&!/^\s*(`{3,}|~{3,})/.test(lines[i]));
  blocks.push({type:'paragraph',text:paragraph.join('\n')});
 }
 return blocks;
}
