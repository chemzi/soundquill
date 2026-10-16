import React,{useState,useEffect,useRef} from 'react';
import Icon from './Icon';
import {saveAnalysisSettings,settingsMessages} from './api-settings-state.js';
const DEFAULT_URL='https://api.deepseek.com/v1',DEFAULT_MODEL='deepseek-v4-flash';
const DEFAULTS={input_budget_bytes:1048576,max_output_tokens:32768,max_output_bytes:2097152,stream_budget_bytes:67108864,request_timeout_seconds:900,idle_timeout_seconds:120};
const fields=[['input_budget_bytes','输入 UTF-8 字节',4096,16777216],['max_output_tokens','输出 token',512,262144],['max_output_bytes','回答 UTF-8 字节',65536,16777216],['stream_budget_bytes','响应流字节',1048576,268435456],['request_timeout_seconds','单次请求总秒数',30,7200],['idle_timeout_seconds','无数据等待秒数',15,600]];
export default function ApiSettings({request}){
 const [limits,setLimits]=useState(DEFAULTS),[approved,setApproved]=useState(false);
 const [url,setUrl]=useState(DEFAULT_URL),[model,setModel]=useState(DEFAULT_MODEL),[key,setKey]=useState(''),[feedback,setFeedback]=useState('loading'),[busy,setBusy]=useState(false),[configured,setConfigured]=useState(false);
 const sequence=useRef(0),saveLock=useRef(false),mounted=useRef(true);
 const [endpoint,setEndpoint]=useState(''),[normalized,setNormalized]=useState(false);
 useEffect(()=>{
  mounted.current=true;
  const load=async()=>{
   if(saveLock.current)return;
   const revision=++sequence.current;
   try{
    const value=await request('/api/settings/analysis');
    if(!mounted.current||revision!==sequence.current)return;
    setUrl(value.base_url||DEFAULT_URL);setModel(value.model||DEFAULT_MODEL);setConfigured(value.configured);setApproved(!!value.text_upload_approved);
    setLimits(Object.fromEntries(fields.map(([name])=>[name,value[name]??DEFAULTS[name]])));setFeedback(value.configured?'loaded':'empty');
   }catch{if(mounted.current&&revision===sequence.current)setFeedback('unavailable');}
  };
  load();window.addEventListener('soundquill-session',load);
  return()=>{mounted.current=false;++sequence.current;window.removeEventListener('soundquill-session',load);};
 },[request]);
 function dirty(){++sequence.current;setFeedback('dirty');setEndpoint('');setNormalized(false);}
 async function save(event){
  event.preventDefault();if(saveLock.current)return;
  saveLock.current=true;++sequence.current;setBusy(true);
  try{
   const value=await saveAnalysisSettings(request,{base_url:url.trim(),model:model.trim(),api_key:key,...limits,allow_text_upload:approved},state=>{if(mounted.current)setFeedback(state);});
   if(value&&mounted.current){setEndpoint(key&&value.completion_url.includes(key)?'':value.completion_url);setNormalized(value.url_normalized===true);setKey('');setUrl(value.base_url||url.trim());setConfigured(value.configured);setApproved(!!value.text_upload_approved);window.dispatchEvent(new Event('soundquill-api-configured'));}
  }finally{saveLock.current=false;if(mounted.current)setBusy(false);}
 }
 const failed=['failed','unavailable'].includes(feedback);
 return <section className="analysis-service-settings">
  <details className="sidebar-detail"><summary><Icon name="settings"/><span>分析服务<small>{busy?'保存中':feedback==='dirty'?'未保存':failed?'保存或连接失败':configured?'本次服务已配置':'待保存设置'}</small></span><Icon name="chevron_right"/></summary>
   <form onSubmit={save} aria-busy={busy}><fieldset disabled={busy} className="analysis-settings-fields">
    <p>通过你选择的兼容 OpenAI 格式服务分析文字。填写后需保存；保存不会测试外部连接。</p>
    <label>HTTPS Base URL<input type="url" required value={url} onChange={e=>{dirty();setUrl(e.target.value);setApproved(false);}} placeholder="服务商提供的 /v1 地址" autoComplete="off"/></label>
    <p className="settings-note">可填服务根地址、/v1 或完整 /chat/completions；完整地址只规范化一次，不会发送请求。</p>
    <label>模型<input required value={model} onChange={e=>{dirty();setModel(e.target.value);setApproved(false);}} placeholder="服务商提供的模型名" autoComplete="off"/></label>
    <label>本次服务 API 密钥<input type="password" required={!configured} autoComplete="off" value={key} onChange={e=>{dirty();setKey(e.target.value);}} placeholder={configured?'留空保留本次密钥':'仅在本次服务内存保存'}/></label>
    <details className="budget-settings"><summary>分析预算</summary>{fields.map(([name,label,min,max])=><label key={name}>{label}<input type="number" min={min} max={max} step="1" required value={limits[name]} onChange={e=>{dirty();setLimits({...limits,[name]:Number(e.target.value)});}}/></label>)}<p className="settings-note">输入与回答按 UTF-8 字节计量；全文自动分块。上限不等于实际消耗或费用。</p></details>
    <label className="upload-approval"><input type="checkbox" checked={approved} onChange={e=>{dirty();setApproved(e.target.checked);}}/><span>同意之后点击发送或一键角色，将当前项目范围的转写、问题、模板及相关对话发送至上述 API。仅发送文字，不上传音视频。更改目的地或取消同意后，停止新分析。</span></label>
    <button className="select" disabled={busy} type="submit">{busy?'正在保存…':'保存分析设置'}</button>
    <p className="settings-note">预算下次打开仍保留。密钥与发送同意仅留本次服务内存，服务重启需重新输入。</p>
   </fieldset></form>
  </details>
  <p className={failed?'settings-error':'settings-status'} role={failed?'alert':'status'} aria-live={failed?'assertive':'polite'} aria-atomic="true">{settingsMessages[feedback]}{feedback==='saved'&&endpoint&&<><br/>{normalized&&'完整接口地址已规范化。'}最终请求地址：{endpoint}</>}</p>
 </section>;
}
