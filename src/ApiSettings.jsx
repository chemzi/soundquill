import React,{useState,useEffect,useRef} from 'react';
import Icon from './Icon';
import {saveAnalysisSettings,settingsMessages,externalStatusMessage} from './api-settings-state.js';
import {resourceFields,loadedLimits,settingsLimits,recommendedLimits} from './analysis-settings-limits.js';
const DEFAULT_URL='https://api.deepseek.com/v1',DEFAULT_MODEL='deepseek-v4-flash';
export default function ApiSettings({request}){
 const [limits,setLimits]=useState(()=>loadedLimits({})),[approved,setApproved]=useState(true),[savedTokens,setSavedTokens]=useState(null),[recommended,setRecommended]=useState(()=>recommendedLimits()),[effective,setEffective]=useState({});
 const [url,setUrl]=useState(DEFAULT_URL),[model,setModel]=useState(DEFAULT_MODEL),[key,setKey]=useState(''),[feedback,setFeedback]=useState('loading'),[busy,setBusy]=useState(false),[configured,setConfigured]=useState(false);
 const sequence=useRef(0),saveLock=useRef(false),mounted=useRef(true),editedLimits=useRef(new Set());
 const externalRequest=useRef(0);
 const [endpoint,setEndpoint]=useState(''),[normalized,setNormalized]=useState(false);
 const [external,setExternal]=useState(null);
 const [expanded,setExpanded]=useState(false),[behavior,setBehavior]=useState({auto_start:true,preanalysis:true,deep_thinking:false,reader_concurrency:4,adaptive_concurrency:true});
 useEffect(()=>{
  mounted.current=true;
  const load=async()=>{
   if(saveLock.current)return;
   const revision=++sequence.current,requestId=++externalRequest.current;
   try{
    const value=await request('/api/settings/analysis');
    if(!mounted.current||revision!==sequence.current)return;
    setUrl(value.base_url||DEFAULT_URL);setModel(value.model||DEFAULT_MODEL);setConfigured(value.configured);setApproved(value.configured?!!value.text_upload_approved:true);setBehavior({auto_start:value.auto_start!==false,preanalysis:value.preanalysis!==false,deep_thinking:value.deep_thinking===true,reader_concurrency:value.reader_concurrency??4,adaptive_concurrency:value.adaptive_concurrency!==false});
    if(requestId===externalRequest.current)setExternal(value);
    setLimits(loadedLimits(value));editedLimits.current.clear();setRecommended(recommendedLimits(value));setEffective(value.effective_limits||value);setSavedTokens(value.max_output_tokens??null);setFeedback(value.configured?'loaded':'empty');
   }catch{if(mounted.current&&revision===sequence.current)setFeedback('unavailable');}
  };
  load();window.addEventListener('soundquill-session',load);
  return()=>{mounted.current=false;++sequence.current;window.removeEventListener('soundquill-session',load);};
 },[request]);
 async function refreshExternal(){
  if(saveLock.current)return;const revision=sequence.current,requestId=++externalRequest.current;
  try{const value=await request('/api/settings/analysis');if(mounted.current&&revision===sequence.current&&requestId===externalRequest.current)setExternal(value);}catch{if(mounted.current&&revision===sequence.current&&requestId===externalRequest.current)setExternal(null);}
 }
 useEffect(()=>{if(!expanded)return;const timer=setInterval(refreshExternal,3000);return()=>clearInterval(timer);},[expanded,request]);
 function dirty(){++sequence.current;setExternal(null);setFeedback('dirty');setEndpoint('');setNormalized(false);}
 function changeLimit(name,value){dirty();editedLimits.current.add(name);setLimits(current=>({...current,[name]:value}));}
 async function save(event){
  event.preventDefault();if(saveLock.current)return;
  saveLock.current=true;++sequence.current;++externalRequest.current;setBusy(true);
  try{
   const value=await saveAnalysisSettings(request,{base_url:url.trim(),model:model.trim(),api_key:key,...settingsLimits(limits,editedLimits.current),allow_text_upload:approved,...behavior},state=>{if(mounted.current)setFeedback(state);});
   if(value&&mounted.current)setExternal(value);
   if(value&&mounted.current){setEndpoint(key&&value.completion_url.includes(key)?'':value.completion_url);setNormalized(value.url_normalized===true);setKey('');setUrl(value.base_url||url.trim());setConfigured(value.configured);setApproved(value.configured?!!value.text_upload_approved:true);setBehavior({auto_start:value.auto_start!==false,preanalysis:value.preanalysis!==false,deep_thinking:value.deep_thinking===true,reader_concurrency:value.reader_concurrency??4,adaptive_concurrency:value.adaptive_concurrency!==false});setLimits(loadedLimits(value));editedLimits.current.clear();setRecommended(recommendedLimits(value));setEffective(value.effective_limits||value);setSavedTokens(value.max_output_tokens??null);window.dispatchEvent(new Event('soundquill-api-configured'));}
  }finally{saveLock.current=false;if(mounted.current)setBusy(false);}
 }
 const failed=['failed','unavailable'].includes(feedback);
 return <section className="analysis-service-settings">
  <details className="sidebar-detail" onToggle={event=>{setExpanded(event.currentTarget.open);if(event.currentTarget.open)refreshExternal();}}><summary><Icon name="settings"/><span>分析服务<small>{busy?'保存中':feedback==='dirty'?'未保存':failed?'保存或连接失败':configured?'本次服务已配置':'待保存设置'}</small></span><Icon name="chevron_right"/></summary>
   <form onSubmit={save} aria-busy={busy}><fieldset disabled={busy} className="analysis-settings-fields">
    <p>选择用于文字分析的服务，填写后保存。</p>
    <label>HTTPS Base URL<input type="url" required value={url} onChange={e=>{dirty();setUrl(e.target.value);setApproved(true);}} placeholder="服务商提供的 /v1 地址" autoComplete="off"/></label>
    <label>模型<input required value={model} onChange={e=>{dirty();setModel(e.target.value);setApproved(true);}} placeholder="服务商提供的模型名" autoComplete="off"/></label>
    <label>本次服务 API 密钥<input type="password" required={!configured} autoComplete="off" value={key} onChange={e=>{dirty();setKey(e.target.value);}} placeholder={configured?'留空保留本次密钥':'仅在本次服务内存保存'}/></label>
    <details className="budget-settings"><summary>可选模型参数</summary>
     <label>每次最大输出 token（可留空）<input name="max_output_tokens" type="number" min="1" max="262144" step="1" value={limits.max_output_tokens} onChange={e=>changeLimit('max_output_tokens',e.target.value)} placeholder="未设置：由服务商决定"/></label>
     {savedTokens!==null&&<p className="settings-note">已保存：{savedTokens} token。</p>}
     <p className="settings-note">留空使用服务商默认。应用接受 1–262144 token，服务商上限可能更低。</p>
     <details><summary>参数说明与参考</summary>
      <p className="settings-note">留空后请求省略 max_tokens；采样温度也不指定。默认参数不是费用上限；模型可能拒绝不支持的值。</p>
      {savedTokens!==null&&<p className="settings-note">历史记录无法区分手动填写与旧版自动填入。已有值保留，清空后保存才会移除。</p>}
      <p className="settings-note">512 token 适合短文字验证，仅用于控制单次输出长度，不是通用质量建议。点击填入后仍需保存。</p>
      <button type="button" onClick={()=>changeLimit('max_output_tokens','512')}>填入 512 token</button>
      <p className="settings-note">Groq qwen/qwen3.8-27b 输出上限参考为 16384 token（2026-10-16核对），旧值 32768 超过该上限。<a href="https://console.groq.com/docs/model/qwen/qwen3.8-27b" target="_blank" rel="noreferrer">模型说明</a></p>
     </details>
    </details>
    <details className="budget-settings"><summary>高级资源限制（可留空）</summary>{resourceFields.map(([name,label,min,max])=><label key={name}>{label}<input name={name} type="number" min={min} max={max} step="1" value={limits[name]} placeholder={`参考 ${recommended[name]}`} onChange={e=>changeLimit(name,e.target.value)}/>{Number.isFinite(effective[name])&&<small>当前生效：{effective[name]}</small>}</label>)}<p className="settings-note">留空继承应用保护；参考数字不会自动填入或保存。除 1.3.1 首次启动迁移旧版 13,000 字节输入限制外，其他自定义值保留；以后主动设置 13,000 也会保留。编辑并清空后保存可恢复默认。资源限制不是费用预算；输入按 UTF-8 字节计量，不是上下文 token；输入默认 1,048,576 字节（1 MiB），并不保证模型能接收同样长度，也不会自动分块。达到保护上限会停止并保留安全部分，不会自动重试。</p></details>
    <p>保存 API 后，当前待处理资料会自动开始文字分析，可能产生服务商费用。音视频保留本机；密钥仅保留在本次服务内存。</p>
    <details className="budget-settings"><summary>自动处理与性能</summary>
     {[['auto_start','资料就绪后自动开始分析'],['preanalysis','转写时预分析已就绪的开篇'],['adaptive_concurrency','遇到限流时暂降并发，成功后逐步恢复'],['deep_thinking','深度思考（DeepSeek V4，等待通常更长）']].map(([name,label])=><label key={name}><input type="checkbox" checked={behavior[name]} onChange={e=>{dirty();setBehavior(v=>({...v,[name]:e.target.checked}));}}/>{label}</label>)}
     <label>同时请求数<select value={behavior.reader_concurrency} onChange={e=>{dirty();setBehavior(v=>({...v,reader_concurrency:Number(e.target.value)}));}}><option value={2}>2</option><option value={4}>4 · 默认</option><option value={8}>8 · 较多独立任务</option><option value={1}>1 · 服务限流时</option></select></label>
     <label><input type="checkbox" checked={approved} onChange={e=>{dirty();setApproved(e.target.checked);}}/>启用此 API 的文字分析（关闭后保存将停止新请求）</label>
    </details>
    <button className="select" disabled={busy} type="submit">{busy?'正在保存…':'保存分析设置'}</button>
    <details className="settings-help"><summary>发送、隐私与设置说明</summary>
     <p>音视频留在本机。资料就绪后默认自动分析；可以在“自动处理与性能”中关闭。保存新目的地后使用该服务；关闭文字分析后停止新请求。</p>
     <p>密钥与发送同意仅保留在本次本地服务内存，服务重启需重新输入。参数设置下次打开仍保留。首次介绍的已读记录不授予文字发送权限。</p>
     <p>可填服务根地址、/v1 或完整 /chat/completions，保存时会规范化地址。保存只由本地服务确认，不测试外部连接。</p>
     <p>资源限制不是费用预算。未设置输出 token 上限时，输出费用上界未知。请求按来源块限制次数，合并前核对报告大小，超限不补发压缩请求或自动重试。</p>
    </details>
   </fieldset></form>
  </details>
  <p className={failed?'settings-error':'settings-status'} role={failed?'alert':'status'} aria-live={failed?'assertive':'polite'} aria-atomic="true">{settingsMessages[feedback]}{feedback==='saved'&&endpoint&&<><br/>{normalized&&'完整接口地址已规范化。'}最终请求地址：{endpoint}</>}</p>
  {!busy&&!failed&&feedback!=='dirty'&&external&&<p className="settings-status" role="status">{externalStatusMessage(external)}</p>}
 </section>;
}
