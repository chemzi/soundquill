import React,{useEffect,useRef} from 'react';
import {markProductIntroRead,PRODUCT_INTRO_VERSION} from './product-welcome-state.js';
export {hasReadProductIntro,markProductIntroRead} from './product-welcome-state.js';

function ProductInformation({detailed=false}){
 return <div className="product-information">
  <h3>本机转写，按来源阅读</h3>
  <p>导入音视频后在本机转写。阅读要点时可点引用回听，音视频不会随文字分析上传。</p>
  <h3>由你选择文字分析服务</h3>
  <p>分析前需在“分析服务”配置 API，并明确同意文字发送。点击发送、一键分析或开启本任务自动分析后，会将相应转写、问题、模板及相关对话发送至所选服务，可能产生服务商费用。</p>
  <h3>从要点回到原文</h3>
  <p>AI 整理可能遗漏或误读。引用帮助核对来源，不能单独证明观点正确；未完成或失败的结果会保留相应状态。</p>
  {detailed&&<>
   <h3>设置与隐私</h3>
   <p>密钥和文字发送同意仅保留在本次本地服务内存，重启需重新输入。目的地或模型变化会撤销同意，取消同意后停止新分析。每次请求继续绑定当前目标、来源与分析计划。</p>
   <p>输出参数和资源限制可在设置中调整，已有数值会保留。资源限制不是费用预算；未指定输出 token 上限时，费用上界未知。应用不会自动重试失败的分析。</p>
   <p>自定义模板用于说明分析要求，不执行命令或读取文件。来源匹配、生成结束证据、原始回答和读取状态可在“来源与生成详情”中查看。</p>
   <p>“开始使用”只在本机记录本版介绍已读，不授予文字发送权限。</p>
  </>}
 </div>;
}

function InformationDialog({title,id,onClose,children,actions}){
 const dialog=useRef(null);
 useEffect(()=>{const node=dialog.current;if(node&&!node.open)node.showModal();return()=>{if(node?.open)node.close();};},[]);
 return <dialog ref={dialog} className="consent-dialog product-welcome" aria-labelledby={id} onCancel={event=>{event.preventDefault();onClose?.();}}>
  <div className="dialog-eyebrow">听见 · {PRODUCT_INTRO_VERSION.split(':')[0]}</div>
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
 return <InformationDialog title="使用说明与服务提示" id="product-terms-title" onClose={onClose} actions={<button className="primary" autoFocus onClick={onClose}>知道了</button>}><ProductInformation detailed/></InformationDialog>;
}
