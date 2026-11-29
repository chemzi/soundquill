import React,{useEffect,useRef} from 'react';
import {markProductIntroRead} from './product-welcome-state.js';
import {bilingual as l,t} from './i18n/index.js';
export {hasReadProductIntro,markProductIntroRead} from './product-welcome-state.js';

function ProductInformation({detailed=false}){
 return <div className="product-information">
  <h3>{l('本机转写，按来源阅读','Local transcription and source reading')}</h3>
  <p>{l('导入音视频后在本机转写。阅读要点时可点引用回听，音视频不会随文字分析上传。','Imported audio and video are transcribed on this computer and stay here. Click a citation to listen back to the source.')}</p>
  <h3>{l('由你选择文字分析服务','Choose your text analysis provider')}</h3>
  <p>{l('分析前需在设置里配置 API，并明确同意文字发送。点击发送、一键分析或开启本任务自动分析后，会将相应转写、问题、模板及相关对话发送至所选服务，可能产生服务商费用。','Set up an API and authorize text sharing in Settings. Sending a question, starting analysis, or turning on automatic analysis can send relevant transcript text, questions, templates, and conversations to that provider. Provider charges may apply.')}</p>
  <h3>{l('从要点回到原文','Check a point against the source')}</h3>
  <p>{l('AI 整理可能遗漏或误读。引用帮助核对来源，不能单独证明观点正确；未完成或失败的结果会保留相应状态。','AI summaries can omit or misread details. Use citations to check context and judge the claim. Incomplete or failed results keep their recorded status.')}</p>
  {detailed&&<>
   <h3>{l('设置与隐私','Settings and privacy')}</h3>
   <p>{l('密钥和文字发送同意仅保留在本次本地服务内存，重启需重新输入。目的地或模型变化会撤销同意，取消同意后停止新分析。每次请求继续绑定当前目标、来源与分析计划。','The API key and text-sharing approval stay in this local service session and clear on restart. Changing the provider or model revokes approval. Revoking approval stops new analysis. Each request is tied to the current destination, source, and analysis plan.')}</p>
   <p>{l('输出参数和资源限制可在设置中调整，已有数值会保留。资源限制不是费用预算；未指定输出 token 上限时，费用上界未知。应用不会自动重试失败的分析。','Settings retains your output parameters and resource limits. Provider prices determine costs, and the maximum cost is unknown when the output token field is empty. You decide when to retry failed analysis.')}</p>
   <p>{l('自定义模板用于说明分析要求，不执行命令或读取文件。来源匹配、生成结束证据、原始回答和读取状态可在“来源与生成详情”中查看。','Templates supply text instructions for analysis. Source and generation details shows source matches, completion evidence, raw answers, and read status.')}</p>
   <p>{l('“开始使用”只在本机记录本版介绍已读，不授予文字发送权限。','Start only records that you read the introduction, on this computer.')}</p>
  </>}
 </div>;
}

function InformationDialog({title,id,onClose,children,actions}){
 const dialog=useRef(null);
 useEffect(()=>{const node=dialog.current;if(node&&!node.open)node.showModal();return()=>{if(node?.open)node.close();};},[]);
 return <dialog ref={dialog} className="consent-dialog product-welcome" aria-labelledby={id} onCancel={event=>{event.preventDefault();onClose?.();}}>
  <div className="dialog-eyebrow">{t('app.name')} · {l('使用说明','Guide')}</div>
  <h2 id={id}>{title}</h2>{children}
  <div className="dialog-actions">{actions}</div>
 </dialog>;
}

export default function ProductWelcome({onClose}){
 function begin(){markProductIntroRead();onClose?.();}
 return <InformationDialog title="欢迎使用听见" id="product-welcome-title" onClose={onClose} actions={<><button className="select" onClick={onClose}>稍后阅读</button><button className="primary" autoFocus onClick={begin}>开始使用</button></>}>
  <ProductInformation/>
  <p className="muted">“开始使用”只记录本版介绍已读，不代表同意文字外发。你可随时从“使用说明”重新查看。</p>
 </InformationDialog>;
}

export function ProductTerms({onClose}){
 return <InformationDialog title={l('使用说明与服务提示','Product and service information')} id="product-terms-title" onClose={onClose} actions={<button className="primary" autoFocus onClick={onClose}>{l('知道了','Done')}</button>}><ProductInformation detailed/></InformationDialog>;
}
