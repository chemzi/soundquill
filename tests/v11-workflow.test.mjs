import test from 'node:test';
import assert from 'node:assert/strict';
import {workflowIntent,createWorkflowClient,reduceWorkflowEvent,phaseResult,acceptWorkflowEvent} from '../src/workflow-client.js';

const job={id:'synthetic-v11',state:'running',asr_attempt_id:'a'};
const configuration={configured:true,text_upload_approved:true,destination_fingerprint:'synthetic-destination'};
const result={analysis_scope:'opening',source_complete:false,points:[{claim:'开篇',citations:[]}]};
const document=()=>({armed:true,state:'armed',job_id:job.id,workflow_id:'w',attempt_id:'a',phases:{opening:{state:'completed',generation_id:'o',reserved:true,result},full:{state:'pending',reserved:false}}});

test('workflow intent captures the chosen detail level, medium by default, without resource changes',()=>{
 for(const detailLevel of ['short','medium','long']){
  const intent=workflowIntent(job,configuration,{requestId:'r',detailLevel});
  assert.equal(intent.detail_level,detailLevel);assert.ok(!('max_output_tokens' in intent)&&!('max_output_bytes' in intent));
 }
 assert.equal(workflowIntent(job,configuration,{requestId:'r'}).detail_level,'medium');
 for(const detailLevel of [null,'invalid',true,1])assert.throws(()=>workflowIntent(job,configuration,{requestId:'r',detailLevel}),/档位/);
});

test('uncertain arm retries preserve the same detail/template snapshot and double clicks share one request',async()=>{
 let workflow={armed:false},posts=[],fail=true;const request=async(path,options={})=>{
  if(path==='/api/settings/analysis')return {...configuration};
  if(options.method==='POST'){
   posts.push(JSON.parse(options.body));if(fail){fail=false;throw Error('synthetic uncertain transport');}
   workflow=document();return structuredClone(workflow);
  }
  if(path.endsWith('/transcript-progress'))return {job_id:job.id,attempt_id:'a',stable:true,revision:'r',segments:[],text:'合成',stable_char_count:2};
  return structuredClone(workflow);
 };
 const client=createWorkflowClient({job,request,pollMs:60000});
 try{
  const first=client.arm(configuration,{requestId:'same-id',template:'analyst',detailLevel:'short'});
  assert.equal(client.arm(configuration,{detailLevel:'long'}),first);
  await assert.rejects(first,/transport/);
  await client.arm(configuration,{requestId:'another-id',template:'review',detailLevel:'long'});
  assert.equal(posts.length,2);assert.deepEqual(posts[0],posts[1]);assert.equal(posts[1].detail_level,'short');assert.equal(posts[1].full_template_id,'analyst');
 }finally{client.dispose();}
});

test('a revised opening is hidden immediately and late opening events cannot revive it',()=>{
 const doc=document();assert.equal(phaseResult(job,doc,'opening'),result);
 const expired=reduceWorkflowEvent(doc,{type:'opening_source_changed',phase:'opening'});
 assert.equal(expired.phases.opening.result,null);assert.equal(expired.phases.opening.source_expired,true);assert.equal(phaseResult(job,expired,'opening'),null);
 const late={type:'analysis_completed',phase:'opening',job_id:job.id,workflow_id:'w',attempt_id:'a',generation_id:'o',seq:10};
 assert.equal(acceptWorkflowEvent(job,expired,late,1),false);assert.equal(expired.phases.full.reserved,false);
 const forged={...doc,phases:{...doc.phases,opening:{...doc.phases.opening,source_expired:true}}};assert.equal(phaseResult(job,forged,'opening'),null);
});
