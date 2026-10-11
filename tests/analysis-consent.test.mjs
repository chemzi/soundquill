import test from 'node:test';import assert from 'node:assert/strict';
import {bindAnalysisConsent,analysisStageLabel} from '../src/analysis-consent.js';
test('approved submission binds question/template to all three current preview identities',()=>{
 const payload={question:'核对来源',template_id:'review',template_version:2},preview={transcript_digest:'source-A',analysis_plan_digest:'plan-A',destination:{configured:true,destination_fingerprint:'dest-A'}};
 assert.deepEqual(bindAnalysisConsent(payload,preview),{...payload,allow_text_upload:true,destination_fingerprint:'dest-A',transcript_digest:'source-A',analysis_plan_digest:'plan-A'});
 assert.equal(payload.allow_text_upload,undefined);
 assert.equal(bindAnalysisConsent(payload,{...preview,analysis_plan_digest:'plan-B'}).analysis_plan_digest,'plan-B');
});
test('incomplete preview and unconfigured destinations cannot silently consent',()=>{
 assert.throws(()=>bindAnalysisConsent({}, {transcript_digest:'source',destination:{configured:true,destination_fingerprint:'dest'}}),/匹配/);
 assert.throws(()=>bindAnalysisConsent({}, {transcript_digest:'source',analysis_plan_digest:'plan',destination:{configured:false}}),/配置/);
});
test('real map/reduce phase and layer are displayed without inferred whole-task progress',()=>{
 assert.equal(analysisStageLabel({stage_name:'chunk_analysis',call_index:8}),'逐块分析原文');
 assert.equal(analysisStageLabel({stage_name:'merge',level:2}),'合并已验证归纳 · 第 2 层');
 assert.equal(analysisStageLabel({stage_name:'merge',level:NaN}),'合并已验证归纳');
});
