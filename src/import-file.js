const TEXT_BYTES=16*1024*1024,TEXT_CHARACTERS=2_000_000,MEDIA_BYTES=2*1024**3;
const mediaExtensions=new Set(['mp4','mov','mkv','mp3','wav']);
const suffix=name=>String(name||'').split(/[\\/]/).pop().split('.').pop().toLowerCase();
const ascii=(bytes,start,end)=>String.fromCharCode(...bytes.slice(start,end));
function mediaSignature(bytes){
 if(bytes.length>=12&&ascii(bytes,0,4)==='RIFF'&&ascii(bytes,8,12)==='WAVE')return new Set(['wav']);
 if(bytes.length>=4&&bytes[0]===0x1a&&bytes[1]===0x45&&bytes[2]===0xdf&&bytes[3]===0xa3)return new Set(['mkv']);
 if(bytes.length>=10&&ascii(bytes,0,3)==='ID3'&&[2,3,4].includes(bytes[3])&&bytes.slice(6,10).every(value=>value<128))return new Set(['mp3']);
 if(bytes.length>=4&&bytes[0]===255&&(bytes[1]&224)===224&&(bytes[1]&24)!==8&&(bytes[1]&6)!==0&&![0,15].includes(bytes[2]>>4)&&(bytes[2]&12)!==12)return new Set(['mp3']);
 if(bytes.length>=16&&ascii(bytes,4,8)==='ftyp'&&new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength).getUint32(0)>=16&&new Set(['qt  ','isom','iso2','iso4','iso5','iso6','avc1','mp41','mp42','M4V ','dash']).has(ascii(bytes,8,12)))return new Set(['mp4','mov']);
 return null;
}
function checkFile(file){
 if(!file||!Number.isSafeInteger(file.size)||file.size<=0||typeof file.slice!=='function')throw Error('请选择非空的本地文件。');
}
function decode(bytes,{partial=false}={}){
 let text;
 try{text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes,{stream:partial});}catch{throw Error('文字文件须为 UTF-8；未替换或丢弃原文。');}
 if(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(text))throw Error('未识别为支持的媒体或文字文件，未启动转写。');
 return text;
}
export async function classifySelectedFile(file){
 checkFile(file);
 if(file.size>MEDIA_BYTES)throw Error('当前版本单文件上限 2GiB。');
 const bytes=new Uint8Array(await file.slice(0,4096).arrayBuffer());
 if(bytes.length!==Math.min(file.size,4096))throw Error('读取文件头不完整，请重新选择文件。');
 const signature=mediaSignature(bytes),extension=suffix(file.name);
 if(signature){
  if(!signature.has(extension))throw Error('媒体内容与扩展名不匹配，请核对文件类型。');
  return {kind:'media',file};
 }
 // Unknown legacy containers still use the existing server-side media validation.
 if(file.size>TEXT_BYTES){if(mediaExtensions.has(extension))return {kind:'media',file};throw Error('文字来源超过 16 MiB 保护上限；不会截断导入。');}
 try{decode(bytes,{partial:file.size>bytes.length});}
 catch(error){if(mediaExtensions.has(extension))return {kind:'media',file};throw error;}
 return {kind:'text',file};
}
export async function readImportText(file){
 checkFile(file);
 if(file.size>TEXT_BYTES)throw Error('文字来源超过 16 MiB 保护上限；不会截断导入。');
 const bytes=new Uint8Array(await file.arrayBuffer());
 if(bytes.length!==file.size)throw Error('文件没有完整读取，请重新选择。');
 const text=decode(bytes);
 let count=0;
 for(const character of text){if(++count>TEXT_CHARACTERS)throw Error('来源超过 200 万字保护上限；不会截断导入。');}
 if(!text.replace(/^\ufeff/,'').trim())throw Error('文件内容为空。');
 return text;
}
