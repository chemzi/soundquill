import test from 'node:test';
import assert from 'node:assert/strict';
import {classifySelectedFile,readImportText} from '../src/import-file.js';
const file=(name,content)=>new File([content],name);
const srt='1\n00:00:01,000 --> 00:00:02,000\n原句。\n';
const wav=new Uint8Array([82,73,70,70,36,0,0,0,87,65,86,69,102,109,116,32]);

test('SRT text in an MP4 filename is classified by content',async()=>{assert.equal((await classifySelectedFile(file('renamed.mp4',srt))).kind,'text');});
test('Supported media signature routes only to media choice',async()=>{assert.equal((await classifySelectedFile(file('audio.wav',wav))).kind,'media');});
test('Mismatching media suffix is rejected',async()=>{await assert.rejects(classifySelectedFile(file('fake.mp4',wav)),/扩展名/);});
test('BOM and CRLF are retained byte for byte',async()=>{const text='\ufeff'+srt.replaceAll('\n','\r\n');assert.equal(await readImportText(file('caption.srt',text)),text);});
test('Invalid UTF8 is never replaced',async()=>{await assert.rejects(readImportText(file('caption.txt',new Uint8Array([255,254,0,65]))),/UTF-8/);});
test('UTF8 cut by header boundary does not reject a valid full text',async()=>{const f=file('text.txt','a'.repeat(4095)+'中');assert.equal((await classifySelectedFile(f)).kind,'text');assert.equal((await readImportText(f)).length,4096);});
test('Text size limit rejects before reading',async()=>{const f={name:'large.txt',size:16*1024*1024+1,slice(){throw Error('must not read')},arrayBuffer(){throw Error('must not read')}};await assert.rejects(readImportText(f),/16 MiB/);});
test('Binary controls and empty text are rejected',async()=>{await assert.rejects(readImportText(file('text.txt','a\0b')),/未识别/);await assert.rejects(readImportText(file('empty.txt','\ufeff\n ')),/为空/);});
test('Legacy MOV without ftyp retains the existing server-validated media route',async()=>{
 const legacy=new Uint8Array([0,0,0,16,109,111,111,118,0,0,0,0,0,0,0,0]);
 assert.equal((await classifySelectedFile(file('legacy.mov',legacy))).kind,'media');
});
