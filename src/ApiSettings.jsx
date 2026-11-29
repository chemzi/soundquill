import React,{useState,useEffect,useRef} from 'react';
import {saveAnalysisSettings,settingsMessages,externalStatusMessage} from './api-settings-state.js';
import {resourceFields,loadedLimits,settingsLimits,recommendedLimits} from './analysis-settings-limits.js';
import {bilingual as b,t} from './i18n/index.js';
const DEFAULT_URL='https://api.deepseek.com/v1',DEFAULT_MODEL='deepseek-v4-flash';
const resourceLabels={
 input_budget_bytes:'Input UTF-8 bytes',max_output_bytes:'Answer UTF-8 bytes',stream_budget_bytes:'Response stream bytes',
 request_timeout_seconds:'Request timeout (seconds)',idle_timeout_seconds:'Idle timeout (seconds)',
};
const feedbackEn={
 loading:'Connecting to the local service…',empty:'Save your provider settings to start.',loaded:'AI is configured for this session.',dirty:'Unsaved changes',saving:'Waiting for the local service to save…',
 saved:'Settings saved. If automatic analysis is on, pending documents will start analysis.',failed:'The local service did not confirm the save. Check the connection and your settings, then retry. No model request was made.',
 unavailable:'Could not load analysis settings. Check the local service.',
};
const externalEn={
 '未启用当前配置的文字发送许可。':'Text sending is off for this provider.',
 '当前配置尚无分层分析请求记录；保存设置不测试外部连接。':'No layered-analysis requests for this provider yet. Saving settings does not test the external connection.',
 '当前配置的最近分层请求正在等待结果。':'The latest layered-analysis request is pending.',
 '当前配置最近一次分层请求已返回，且通过结构与来源校验；不代表语义已核实。':'The latest layered-analysis response passed structure and source checks. Review its meaning against the source.',
 '当前配置最近一次分层请求已返回，但未通过结构或来源校验。':'The latest layered-analysis response failed structure or source checks.',
 '当前配置最近一次分层请求失败；不沿用之前的成功状态。':'The latest layered-analysis request failed. Earlier results are kept.',
 '当前配置最近一次分层请求超时；连接可能仍在结束中。':'The latest layered-analysis request timed out. The connection may still be closing.',
 '当前配置最近一次分层请求已取消；不作为成功验证。':'The latest layered-analysis request was cancelled.',
 '当前配置暂无可确认的分层请求结果。':'No confirmed layered-analysis result for this provider yet.',
};
export default function ApiSettings({request,onClose,onKeyDirtyChange,onBusyChange,children}){
 const [limits,setLimits]=useState(()=>loadedLimits({})),[approved,setApproved]=useState(true),[savedTokens,setSavedTokens]=useState(null),[recommended,setRecommended]=useState(()=>recommendedLimits()),[effective,setEffective]=useState({});
 const [url,setUrl]=useState(DEFAULT_URL),[model,setModel]=useState(DEFAULT_MODEL),[key,setKey]=useState(''),[feedback,setFeedback]=useState('loading'),[busy,setBusy]=useState(false),[configured,setConfigured]=useState(false);
 const sequence=useRef(0),saveLock=useRef(false),mounted=useRef(true),editedLimits=useRef(new Set());
 const externalRequest=useRef(0);
 const [endpoint,setEndpoint]=useState(''),[normalized,setNormalized]=useState(false);
 const [external,setExternal]=useState(null);
 const [showKey,setShowKey]=useState(false),[expanded,setExpanded]=useState(false),[behavior,setBehavior]=useState({auto_start:true,preanalysis:true,deep_thinking:false,reader_concurrency:4,adaptive_concurrency:true});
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
 function revealInvalidField(event){
  for(let details=event.target.closest('details');details;details=details.parentElement?.closest('details'))details.open=true;
 }
 async function save(event){
  event.preventDefault();if(saveLock.current)return;
  saveLock.current=true;++sequence.current;++externalRequest.current;setBusy(true);onBusyChange?.(true);
  try{
   const value=await saveAnalysisSettings(request,{base_url:url.trim(),model:model.trim(),api_key:key,...settingsLimits(limits,editedLimits.current),allow_text_upload:approved,...behavior},state=>{if(mounted.current)setFeedback(state);});
   if(value&&mounted.current)setExternal(value);
   if(value&&mounted.current){setEndpoint(key&&value.completion_url.includes(key)?'':value.completion_url);setNormalized(value.url_normalized===true);setKey('');setShowKey(false);onKeyDirtyChange?.(false);setUrl(value.base_url||url.trim());setConfigured(value.configured);setApproved(value.configured?!!value.text_upload_approved:true);setBehavior({auto_start:value.auto_start!==false,preanalysis:value.preanalysis!==false,deep_thinking:value.deep_thinking===true,reader_concurrency:value.reader_concurrency??4,adaptive_concurrency:value.adaptive_concurrency!==false});setLimits(loadedLimits(value));editedLimits.current.clear();setRecommended(recommendedLimits(value));setEffective(value.effective_limits||value);setSavedTokens(value.max_output_tokens??null);window.dispatchEvent(new Event('soundquill-api-configured'));}
  }finally{saveLock.current=false;if(mounted.current){setBusy(false);onBusyChange?.(false);}}
 }
 const failed=['failed','unavailable'].includes(feedback);
 const externalStatus=external&&externalStatusMessage(external);
 const behaviorLabels=[
  ['auto_start',t('settings.reading.autoAnalyze')],
  ['preanalysis',b('转写时预分析已就绪的开篇','Pre-analyze the opening while transcription runs')],
  ['adaptive_concurrency',b('遇到限流时暂降并发，成功后逐步恢复','Reduce parallel requests during rate limits and restore them as requests succeed')],
  ['deep_thinking',b('深度思考（DeepSeek V4，等待通常更长）','Deep thinking (DeepSeek V4, usually slower)')],
 ];
 return <>
  <div className="settings-body">
   <section className="analysis-service-settings">
    <form id="analysis-settings-form" onSubmit={save} onInvalid={revealInvalidField} aria-busy={busy}>
     <fieldset disabled={busy} className="analysis-settings-fields">
      <section className="settings-section">
       <h3>{t('settings.ai.heading')}</h3>
       <p>{t('settings.ai.description')}</p>
       <div className="field"><label htmlFor="s-url">HTTPS {t('settings.ai.baseUrl')}</label><input id="s-url" name="base_url" type="url" required value={url} onChange={e=>{dirty();setUrl(e.target.value);setApproved(true);}} placeholder={t('settings.ai.baseUrlPlaceholder')} autoComplete="off" spellCheck={false}/></div>
       <div className="field"><label htmlFor="s-model">{t('settings.ai.model')}</label><input id="s-model" name="model" required value={model} onChange={e=>{dirty();setModel(e.target.value);setApproved(true);}} placeholder={t('settings.ai.modelPlaceholder')} autoComplete="off" spellCheck={false}/></div>
       <div className="field"><label htmlFor="s-key">{b('本次会话 API 密钥','Session API key')}</label><div className="key-field">
        <input id="s-key" name="api_key" type={showKey?'text':'password'} required={!configured} autoComplete="off" spellCheck={false} value={key} onChange={e=>{dirty();setKey(e.target.value);onKeyDirtyChange?.(!!e.target.value);}} placeholder={configured?b('留空保留本次密钥','Leave blank to keep the current key'):t('settings.ai.apiKeyPlaceholder')} aria-describedby="s-key-note"/>
        <button className="select" type="button" onClick={()=>setShowKey(!showKey)}>{t(showKey?'settings.ai.hideKey':'settings.ai.showKey')}</button>
       </div><span className="field-help" id="s-key-note">{t('settings.ai.apiKeyNote')}</span></div>
       <p className="settings-note">{b('保存 API 后，启用自动分析时，当前待处理资料会开始文字分析，可能产生服务商费用。','Saving can start text analysis for pending documents when automatic analysis is on. Provider charges may apply.')}</p>
      </section>
      <section className="settings-section">
       <h3>{t('settings.reading.heading')}</h3>
       {behaviorLabels.map(([name,label])=><label className="toggle" key={name}><input type="checkbox" name={name} role="switch" checked={behavior[name]} onChange={e=>{dirty();setBehavior(v=>({...v,[name]:e.target.checked}));}}/><span>{label}</span></label>)}
       <div className="settings-row"><label htmlFor="s-conc">{t('settings.reading.concurrency')}<small className="field-help">{t('settings.reading.concurrencyHint')}</small></label><select id="s-conc" name="reader_concurrency" value={behavior.reader_concurrency} onChange={e=>{dirty();setBehavior(v=>({...v,reader_concurrency:Number(e.target.value)}));}}><option value={2}>2</option><option value={4}>{b('4 · 默认','4 · Default')}</option><option value={8}>{b('8 · 较多独立任务','8 · More independent tasks')}</option><option value={1}>{b('1 · 服务限流时','1 · During rate limits')}</option></select></div>
       <label className="toggle"><input type="checkbox" name="allow_text_upload" role="switch" checked={approved} onChange={e=>{dirty();setApproved(e.target.checked);}}/><span>{b('启用此 API 的文字分析（关闭后保存将停止新请求）','Enable text analysis with this API. Turn it off and save to stop new requests.')}</span></label>
      </section>
      <details className="advanced-details" onToggle={event=>{setExpanded(event.currentTarget.open);if(event.currentTarget.open)refreshExternal();}}>
       <summary>{t('settings.advanced.summary')}</summary>
       <div className="details-body">
        <h4>{t('settings.advanced.limitsHeading')}</h4>
        <div className="field">
         <label htmlFor="s-tokens">{t('settings.advanced.maxOutputTokens')}</label>
         <input id="s-tokens" name="max_output_tokens" type="number" min="1" max="262144" step="1" value={limits.max_output_tokens} onChange={e=>changeLimit('max_output_tokens',e.target.value)} placeholder="—"/>
         {savedTokens!==null&&<span className="field-help">{b(`已保存：${savedTokens} token。`,`Saved: ${savedTokens} tokens.`)}</span>}
         <span className="field-help">{b('留空使用服务商默认。应用接受 1–262144 token，服务商上限可能更低。','Leave blank for the provider default. The app accepts 1–262144 tokens. Your provider may have a lower limit.')}</span>
        </div>
        <details className="budget-settings"><summary>{b('参数说明与参考','Parameter notes and reference')}</summary>
         <div className="details-body">
          <p className="settings-note">{b('留空后请求省略 max_tokens；采样温度也不指定。默认参数不是费用上限；模型可能拒绝不支持的值。','Leave blank to omit max_tokens. The app also leaves sampling temperature unset. The provider may reject unsupported values. Defaults do not cap costs.')}</p>
          {savedTokens!==null&&<p className="settings-note">{b('历史记录无法区分手动填写与旧版自动填入。已有值保留，清空后保存才会移除。','Existing records do not indicate whether a value was entered by hand. The saved value is kept until you clear it and save.')}</p>}
          <p className="settings-note">{b('512 token 适合短文字验证，仅用于控制单次输出长度，不是通用质量建议。点击填入后仍需保存。','512 tokens can be useful in short verification runs. It caps the length of one response. Save to apply it.')}</p>
          <button className="select" type="button" onClick={()=>changeLimit('max_output_tokens','512')}>{b('填入 512 token','Enter 512 tokens')}</button>
          <p className="settings-note">{b('Groq qwen/qwen3.8-27b 输出上限参考为 16384 token（2026-10-16 核对），旧值 32768 超过该上限。','The Groq qwen/qwen3.8-27b output limit was 16384 tokens when last checked (2026-10-16). The old value of 32768 exceeds that limit.')} <a href="https://console.groq.com/docs/model/qwen/qwen3.8-27b" target="_blank" rel="noreferrer">{b('模型说明','Model documentation')}</a></p>
         </div>
        </details>
        <details className="budget-settings"><summary>{b('高级资源限制（可留空）','Advanced resource limits (optional)')}</summary>
         <div className="details-body">{resourceFields.map(([name,label,min,max])=><div className="field" key={name}><label htmlFor={name}>{b(label,resourceLabels[name])}</label><input id={name} name={name} type="number" min={min} max={max} step="1" value={limits[name]} placeholder={b(`参考 ${recommended[name]}`,`Suggested: ${recommended[name]}`)} onChange={e=>changeLimit(name,e.target.value)}/>{Number.isFinite(effective[name])&&<small className="field-help">{b(`当前生效：${effective[name]}`,`Effective: ${effective[name]}`)}</small>}</div>)}
          <p className="settings-note">{b('留空继承应用保护。参考值不会自动保存。1.3.1 首次启动会迁移旧版 13,000 字节限制；其余自定义值保留。以后主动设置 13,000 也会保留。编辑并清空后保存可恢复默认。输入按 UTF-8 字节计量，默认 1,048,576 字节（1 MiB）。模型自身限制可能更低，超限时停止并保留安全部分。','Leave blank to use the app safeguards. Suggested values are not saved automatically. Version 1.3.1 migrated the old 13,000-byte limit at startup and kept other overrides. Any new 13,000-byte setting is kept. Clear and save an override to restore the default. Input is measured in UTF-8 bytes, with a default of 1,048,576 bytes (1 MiB). The model may have a lower limit. Reaching a guard stops the request and preserves safe partial results.')}</p>
         </div>
        </details>
        <h4>{t('settings.advanced.privacyHeading')}</h4>
        <ul className="privacy-list">
         <li>{b('音视频留在本机。分析只向你配置的服务发送文字。关闭文字分析并保存后停止新请求。','Audio and video stay on this computer. Analysis sends text to your configured provider. Turn text analysis off and save to stop new requests.')}</li>
         <li>{b('密钥与发送同意仅保留在本次本地服务内存。服务重启需重新输入密钥并确认文字发送。参数下次打开仍保留，阅读说明不会授予发送权限。','The local service keeps the key and text-sending permission in memory for this session. After a restart, enter the key and confirm text sending again. Other settings are retained. Reading this notice does not grant permission.')}</li>
         <li>{b('可填服务根地址、/v1 或完整 /chat/completions，保存时规范化。保存只由本地服务确认，不测试外部连接。','Enter the service root, /v1, or the full /chat/completions URL. The local service normalizes it on save. Saving does not test the external connection.')}</li>
         <li>{b('资源限制不是费用上限。未指定输出 token 上限时，输出费用上界未知。外发前核对 UTF-8 字节，单次请求超限不会自动拆分；合并前核对报告大小，超限不补发压缩请求。失败仅由用户显式重试。','Resource limits do not cap charges. Without an output token limit, the maximum output cost is unknown. UTF-8 bytes are checked before sending. Oversized requests are not automatically split, and merge reports are checked before sending. The app does not send extra compression requests or retry failures automatically.')}</li>
         <li>{b('正文超过十万个非空白字符时，开始分析前会询问。每次请求绑定目标、来源与分析计划。问题、模板和相关对话随文字发送，可能产生服务商费用。','Analysis requires confirmation for more than 100,000 non-whitespace characters. Each request is bound to its destination, source and analysis plan. Questions, templates and relevant conversation accompany the text, and provider charges may apply.')}</li>
         <li>{b('自定义模板描述分析要求。引用可用于核对原文，来源匹配和生成结束状态可在「来源与生成详情」中查看。','Custom templates describe analysis instructions. Check citations against the original. Source and generation details show citation matches and response completion.')}</li>
        </ul>
        {externalStatus&&<p className="settings-status" role="status">{b(externalStatus,externalEn[externalStatus]||externalStatus)}</p>}
       </div>
      </details>
     </fieldset>
    </form>
   </section>
   {children}
  </div>
  <footer>
   <p className={failed?'settings-error':'settings-status'} role={failed?'alert':'status'} aria-live={failed?'assertive':'polite'} aria-atomic="true">{b(settingsMessages[feedback],feedbackEn[feedback])}{feedback==='saved'&&endpoint&&<><br/>{normalized&&b('完整接口地址已规范化。','Endpoint normalized. ')}{b('最终请求地址：','Request URL: ')}{endpoint}</>}</p>
   <div className="actions">{onClose&&<button className="select" type="button" onClick={onClose} disabled={busy}>{t('common.cancel')}</button>}<button className="primary" disabled={busy} type="submit" form="analysis-settings-form">{t(busy?'common.saving':'common.save')}</button></div>
  </footer>
 </>;
}
