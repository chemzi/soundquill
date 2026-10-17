import test from 'node:test';
import assert from 'node:assert/strict';
import {exportFilename,saveDesktopExport} from '../src/desktop-files.js';

test('export names keep a useful media stem and explicit reading timing',()=>{
 assert.equal(exportFilename('课程：第一讲.mp4','srt',{reading:true}),'课程：第一讲-按句字幕.srt');
 assert.equal(exportFilename('课程.mp4','vtt',{reading:true,approximate:true}),'课程-按句字幕-近似时间.vtt');
 assert.equal(exportFilename('CON.mp4','txt'),'听见-CON.txt');
 assert.equal(exportFilename('bad/name?.wav','json'),'bad name.json');
});
test('native export receives the exact fetched bytes and returns the actual path',async()=>{
 const text='WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n公开内容。\n';let path,call;
 const result=await saveDesktopExport({id:'public',name:'课程.mp4',extension:'vtt',reading:true,
  fetcher:async p=>{path=p;return new Response(text);},invoke:async(command,payload)=>{call={command,payload};return {status:'saved',path:'C:\\public\\课程.vtt'};}});
 assert.equal(path,'/api/jobs/public/export/vtt?layout=reading');
 assert.equal(call.command,'native_save_export');assert.equal(new TextDecoder().decode(Uint8Array.from(call.payload.bytes)),text);
 assert.equal(result.path,'C:\\public\\课程.vtt');
});
test('save cancellation is quiet and export failure never opens a save dialog',async()=>{
 assert.deepEqual(await saveDesktopExport({id:'public',name:'课程',extension:'srt',fetcher:async()=>new Response('public'),invoke:async()=>({status:'cancelled'})}),{status:'cancelled'});
 let dialogs=0;
 await assert.rejects(()=>saveDesktopExport({id:'public',extension:'srt',fetcher:async()=>new Response('',{status:409}),invoke:async()=>{dialogs++;}}),/无法生成/);
 assert.equal(dialogs,0);
 await assert.rejects(()=>saveDesktopExport({id:'public',extension:'srt',fetcher:async()=>new Response('public'),invoke:async()=>{throw Error('目标目录不可写');}}),/不可写/);
});
