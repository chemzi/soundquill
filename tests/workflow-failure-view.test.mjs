import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import WorkflowContent,{CitationDiagnostics} from '../src/WorkflowContent.js';
import {phaseFailure,workflowStates} from '../src/workflow-failure.js';
import {phaseResult,reduceWorkflowEvent,createWorkflowClient} from '../src/workflow-client.js';
const job={id:'synthetic',state:'completed',asr_attempt_id:'a'};
const report=scope=>({analysis_scope:scope,source_complete:scope==='full',points:[{claim:scope==='opening'?'开篇已验证观点':'完整全文观点',citations:[]}],uncertainty:'核对原文'});
const doc={armed:true,job_id:job.id,workflow_id:'w',attempt_id:'a',state:'completed_with_failure',phases:{opening:{state:'completed',reserved:true,result:report('opening')},full:{state:'failed',reserved:true,error_code:'report_budget_exceeded',failure_stage:'report_validation',report_actual_bytes:4668,report_limit_bytes:2830,report_budget_kind:'intermediate',failure_call_index:1}}};
const render=workflow=>renderToStaticMarkup(React.createElement(WorkflowContent,{job,workflow,seek(){}}));
test('failed report shows bounded reason and stage, never says waiting',()=>{
 const html=render(doc);assert.match(html,/报告校验阶段/);assert.match(html,/4668 \/ 2830 UTF-8 字节/);assert.match(html,/不会自动重试/);assert.match(html,/开篇已验证观点/);
 assert.ok(!html.includes('等待已保存结果')&&!html.includes('完整全文观点'));
 assert.equal(workflowStates.completed_with_failure,'自动阶段已结束，部分阶段失败');
});
test('legacy unknown errors, cancellation and interruption do not echo raw values or imply waiting',()=>{
 for(const state of ['failed','cancelled','interrupted']){
  const workflow=structuredClone(doc);workflow.phases.full={state,error_code:'PRIVATE-ERROR',error_message:'PRIVATE-RESPONSE',failure_stage:'PRIVATE-STAGE'};
  const html=render(workflow);assert.ok(!html.includes('PRIVATE')&&!html.includes('等待已保存结果'));
 }
 assert.match(phaseFailure({state:'failed',error_code:'toString'}).reason,/具体原因/);
 assert.match(phaseFailure({state:'failed',error_code:'http_error',http_status:400}).detail,/HTTP 400/);
});
test('completed full becomes primary and opening remains in a review disclosure',()=>{
 const workflow=structuredClone(doc);workflow.state='completed';workflow.phases.full={state:'completed',reserved:true,result:report('full')};
 const html=render(workflow);assert.match(html,/<details><summary>回看开篇初判/);
 assert.ok(html.indexOf('完整全文观点')<html.indexOf('开篇已验证观点'));
 workflow.phases.full.result.source_complete=false;assert.equal(phaseResult(job,workflow,'full'),null);assert.ok(!render(workflow).includes('<details><summary>回看'));
});
test('full priority preserves completed results and still discards unfinished drafts and late events',()=>{
 const preserved=reduceWorkflowEvent(doc,{type:'full_priority'});assert.equal(phaseResult(job,preserved,'opening').analysis_scope,'opening');
 const running=structuredClone(doc);running.phases.opening={state:'running',result:null,draft:{text:'unverified'}};
 const reduced=reduceWorkflowEvent(running,{type:'full_priority'});assert.equal(reduced.phases.opening.draft,null);assert.equal(phaseResult(job,reduced,'opening'),null);
 for(const state of ['superseded','cancelled','interrupted'])assert.equal(phaseResult(job,{...preserved,state},'opening'),null);
});
test('read refresh retains only explicitly verified saved-event opening; it never POSTs',async()=>{
 const legacy=structuredClone(doc);legacy.phases.opening={state:'superseded',result:null,saved_result:report('opening'),saved_result_verified:true,saved_result_origin:'matching-validated-event'};
 const calls=[];const client=createWorkflowClient({job,request:async(path,options)=>{calls.push([path,options?.method]);return path.endsWith('transcript-progress')?{job_id:job.id,attempt_id:'a',stable:true,revision:'r',segments:[]}:structuredClone(legacy);}});
 try{
  await client.refresh();await client.refresh();assert.equal(phaseResult(job,client.read().workflow,'opening').analysis_scope,'opening');assert.ok(calls.every(([,method])=>!method));
  const unsafe=structuredClone(legacy);unsafe.phases.opening.saved_result_verified=false;assert.equal(phaseResult(job,unsafe,'opening'),null);
 }finally{client.dispose();}
});

test('prototype stage keys stay generic and preflight exposes actual request bytes',()=>{
 for(const failure_stage of ['toString','__proto__'])assert.equal(phaseFailure({state:'failed',failure_stage}).detail,'');
 const value=phaseFailure({state:'failed',error_code:'request_input_limit',failure_stage:'request_preflight',request_actual_bytes:14000,request_limit_bytes:13000,failure_call_index:3});
 assert.match(value.reason,/该次请求未发送/);assert.match(value.detail,/14000 \/ 13000 UTF-8 字节/);assert.match(value.detail,/发送前检查阶段/);
 const workflow=structuredClone(doc);workflow.phases.full.error_code='inconsistent_stream';const html=render(workflow);
 assert.match(html,/明确结束后继续输出正文/);assert.match(html,/矛盾的结束原因/);assert.match(html,/回答保持失败，未发布/);assert.equal(workflow.phases.full.state,'failed');assert.doesNotMatch(html,/等待已保存结果/);
});
test('source-bound failed raw draft stays available in a closed disclosure, never a formal answer',()=>{
 const workflow=structuredClone(doc);Object.assign(workflow.phases.full,{scope:'full',attempt_id:'a',generation_id:'g',input_revision:'r',draft:{text:'<script>raw</script>',validated:false,format:'json-draft'}});
 const html=render(workflow);assert.match(html,/<details class="draft">/);assert.doesNotMatch(html,/<details class="draft" open/);assert.match(html,/&lt;script&gt;raw/);assert.match(html,/可能仅覆盖一个分块/);
 workflow.phases.full.error_code='credential_reflection';assert.ok(!render(workflow).includes('&lt;script&gt;raw'));
});

const diagnostic={schema_version:1,status:'partial',source_binding:{kind:'snapshot',digest:'source'},response:{sha256:'answer',completion:'incomplete',scope:'source-chunk'},identity:{generation_id:'g',call_index:1},counts:{points_total:2,points_matched:1,points_failed:1},issues:['call_scope_unknown'],points:[{index:0,status:'matched',claim:'普通视频的主要观点',citations:[{index:0,status:'matched',segment_id:'seg000001',quote:'原文',source_locator:{segment_id:'seg000001',start:12,end:15}}]},{index:3,status:'failed',claim:'未通过的观点',citations:[{index:2,status:'failed',reason:'quote_mismatch',segment_id:'seg000004',quote:'<script>合成引文</script>',start:999,source_locator:{segment_id:'seg000004',start:20,end:24}}]}]};
test('citation diagnostics keep matched content readable and failed original indexes explicit without promoting completion',()=>{
 const html=renderToStaticMarkup(React.createElement(CitationDiagnostics,{report:diagnostic,seek(){}}));
 assert.match(html,/普通视频的主要观点/);assert.match(html,/原索引 3/);assert.match(html,/引用原索引 2/);assert.match(html,/引文与指定来源不一致/);assert.match(html,/seg000004/);assert.match(html,/回答尚未完成/);assert.match(html,/仅为一个分块/);assert.match(html,/不证明观点正确/);assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>/);
 for(const [code,reason] of [['invalid_claim','要点文字无效'],['missing_citations','缺少来源引用'],['citation_limit','引用数量超过保护上限'],['invalid_uncertainty','不确定性说明无效'],['missing_uncertainty','资料不足但缺少说明']]){
  const issueHtml=renderToStaticMarkup(React.createElement(CitationDiagnostics,{report:{...diagnostic,points:[{index:7,status:'failed',citations:[],issues:[code]}]}}));
  assert.match(issueHtml,/原索引 7/);assert.ok(issueHtml.includes(reason));assert.doesNotMatch(issueHtml,/缺少有效引用或详细诊断/);
 }
 const unknown=renderToStaticMarkup(React.createElement(CitationDiagnostics,{report:{...diagnostic,response:{completion:'unknown',scope:'unknown'}}}));assert.match(unknown,/结束证据未知，不能认定全文已完成/);assert.match(unknown,/覆盖范围未知/);
});
test('a workflow failure can show citation matches while retaining its failed state and closed raw JSON',()=>{
 const workflow=structuredClone(doc);Object.assign(workflow.phases.full,{scope:'full',attempt_id:'a',generation_id:'g',input_revision:'r',validation_report:diagnostic,draft:{text:'{"synthetic":true}',validated:false,format:'json-draft'}});
 const html=render(workflow);assert.match(html,/普通视频的主要观点/);assert.match(html,/报告超过回答字节保护上限/);assert.match(html,/<details class="draft">/);assert.match(html,/回答尚未完成/);assert.equal(workflow.phases.full.state,'failed');assert.equal(workflow.phases.full.result,undefined);
});

test('pause segmentation explains its actual opening availability without experiment labels',()=>{
 const pending=structuredClone(doc);pending.state='armed';pending.phases.opening={state:'pending'};pending.phases.full={state:'pending'};
 const renderJob=job=>renderToStaticMarkup(React.createElement(WorkflowContent,{job,workflow:pending,seek(){}}));
 assert.match(renderJob({...job,state:'running'}),/等待足够的开篇原文/);
 const html=renderJob({...job,state:'running',input_boundary_policy:'pause-safe-v1'});
 assert.match(html,/不提供开篇增量或初判/);assert.match(html,/等待转写完成/);assert.ok(!html.includes('达到1000字'));
 const completed=renderJob({...job,state:'completed',input_boundary_policy:'pause-safe-v1'});assert.match(completed,/本次未运行开篇初判/);assert.doesNotMatch(html+completed,/实验|测试/);
});
test('matched reading remains outside default-closed diagnostics while failure stays explicit',()=>{
 const html=renderToStaticMarkup(React.createElement(CitationDiagnostics,{report:diagnostic,seek(){},rawDraft:'合成原始回答'}));
 const split=html.indexOf('<details class="source-details">');assert.ok(split>0);const reading=html.slice(0,split),details=html.slice(split);
 assert.match(reading,/普通视频的主要观点/);assert.match(reading,/回答尚未完成/);assert.doesNotMatch(reading,/指定来源引用匹配的部分内容|引用匹配只说明|结束证据|引用匹配 1\/2|原索引/);
 assert.match(details,/来源与生成详情/);assert.match(details,/引用匹配 1\/2/);assert.match(details,/原索引 3/);assert.match(details,/合成原始回答/);assert.doesNotMatch(html,/<details class="source-details" open/);
 const workflow=structuredClone(doc);Object.assign(workflow.phases.full,{error_code:'credential_reflection',validation_report:diagnostic});const protectedHtml=render(workflow);assert.doesNotMatch(protectedHtml,/普通视频的主要观点|未通过的观点/);assert.match(protectedHtml,/凭据保护/);
});
