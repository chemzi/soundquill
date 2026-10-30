import test from 'node:test';
import assert from 'node:assert/strict';
import {responseJSON} from '../src/http-response.js';
const response=(body,status=200,type='application/json')=>new Response(body,{status,headers:{'content-type':type}});
test('non-JSON and HTML 500 keep HTTP identity and never echo body or parse SyntaxError',async()=>{
 for(const type of ['text/plain','text/html'])await assert.rejects(responseJSON(response('Internal Server Error private-marker',500,type)),e=>e.status===500&&e.code==='local_http_error'&&!/Unexpected|private-marker|Internal Server/.test(e.message));
});
test('typed storage errors and JSON detail preserve safe code and budget',async()=>{
 await assert.rejects(responseJSON(response(JSON.stringify({code:'storage_full',detail:'ignored'}),507)),e=>e.code==='storage_full'&&/存储空间不足/.test(e.message));
 await assert.rejects(responseJSON(response(JSON.stringify({detail:'来源版本已变化'}),409)),/来源版本已变化/);
 await assert.rejects(responseJSON(response(JSON.stringify({detail:{code:'budget_required',budget:{characters:100001}}}),428)),e=>e.code==='budget_required'&&e.detail.budget.characters===100001);
});
test('invalid success responses fail safely, valid JSON is unchanged',async()=>{
 for(const value of [response('secret-invalid',200),response('secret-html',200,'text/html')])await assert.rejects(responseJSON(value),e=>e.code==='invalid_local_response'&&!/secret/.test(e.message));
 assert.deepEqual(await responseJSON(response('{"ok":true}')),{ok:true});
});
