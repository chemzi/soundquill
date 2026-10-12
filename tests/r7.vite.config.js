import {mergeConfig} from 'vite';
import base from '../vite.config.js';
export default mergeConfig(base,{server:{host:'127.0.0.1',port:5178,strictPort:true},plugins:[{
 name:'r7-isolated-qa',enforce:'pre',
 transform(code,id){if(id.replaceAll('\\','/').endsWith('/src/main.jsx'))return code.replace("const API='http://127.0.0.1:8765';","const API='http://127.0.0.1:9901';");},
 transformIndexHtml(html){return html.replace('<body>','<body><div style="padding:4px;background:#f0ead7;text-align:center;font:12px Segoe UI">隔离前端测试 · 合成内容与模拟 API · 非原生桌面验收</div>');}
}]});
