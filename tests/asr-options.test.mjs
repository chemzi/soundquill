import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {asrJobUrl,apiUrl,trialBuild} from '../src/asr-options.js';
test('default request is baseline, experimental Nano only explicit',()=>{
 assert.equal(trialBuild,false);assert.equal(apiUrl,'http://127.0.0.1:8765');
 assert.equal(asrJobUrl('nano'),'/api/jobs?provider=nano');
 assert.equal(asrJobUrl('nano',false),'/api/jobs?provider=nano');
 assert.equal(asrJobUrl('nano',true),'/api/jobs?provider=nano&input_boundary_policy=pause-safe-v1');
 assert.equal(asrJobUrl('sensevoice',true),'/api/jobs?provider=sensevoice');
});

test('SenseVoice option advertises timed transcription in both locales',()=>{
 const main=readFileSync(new URL('../src/main.jsx',import.meta.url),'utf8');
 assert.match(main,/<option value="sensevoice"[^>]*>\{l\('极速转写与字幕 · SenseVoice（默认）','Fast transcription with timestamps · SenseVoice \(default\)'\)\}/);
});
