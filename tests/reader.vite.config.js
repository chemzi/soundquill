import {mergeConfig} from 'vite';
import base from '../vite.config.js';
export default mergeConfig(base,{cacheDir:'.runtime/vite-reader-qa',server:{host:'127.0.0.1',port:1421,strictPort:true},plugins:[{
 name:'reader-synthetic-only',enforce:'pre',
 transform(code,id){if(id.replaceAll('\\','/').endsWith('/src/main.jsx'))return code.replace("const API='http://127.0.0.1:8765';","const API='http://127.0.0.1:9913';");},
 transformIndexHtml(html){return html.replace('<body>','<body><div class="reader-qa-banner">合成 UI 验收 · 假请求／无真实模型 · <a href="http://127.0.0.1:9913/__qa" target="_blank">验收计数与模拟事件</a></div><style>.reader-qa-banner{height:28px;padding:5px 12px;font:12px Segoe UI;background:#fff3cd;color:#574a29}.shell.is-workbench,.shell.is-workbench main{height:calc(100dvh - 28px)}</style>');}
}]});
