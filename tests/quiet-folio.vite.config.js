// QA only. Production config keeps the authenticated 8765 desktop API unchanged.
import {mergeConfig} from 'vite';
import base from '../vite.config.js';
export default mergeConfig(base,{server:{host:'127.0.0.1',port:4174,strictPort:true},plugins:[{
 name:'quiet-folio-isolated-qa',
 enforce:'pre',
 transform(code,id){if(id.replaceAll('\\','/').endsWith('/src/main.jsx'))return code.replace("const API='http://127.0.0.1:8765';","const API='http://127.0.0.1:9876';");},
 transformIndexHtml(html){return html.replace('<body>','<body><div style="padding:5px 15px;background:#ede3c5;color:#5c4a27;font:12px Segoe UI,Microsoft YaHei UI;text-align:center">隔离 UI 验收 · 合成媒体与模拟接口 · 无真实 API 调用</div>');}
}]});
