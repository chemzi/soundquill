# 01 纸间 · Quiet Folio 前端交接

这是用户选定 01 方向的独立前端实施，现按后续要求增量调整为 Windows 11 Fluent。以 f126bb4743ea2710a4731073766d80d13e736a2a 建立独立工作树；前版读取9752dd长文契约，本次读取最新固定后端3091d4a的审核/预算契约，没有合并后端。

## 实际行为

- 保留选定品牌森林绿和原文阅读与对话双栏，背景改克制中性灰/白；较窄窗口改纵向排列。系统 Segoe UI Variable / Segoe UI / Microsoft YaHei UI，正文14px、标题20–28px、说明12px。历史对话单独滚动，当前轮次问题显露；键盘 focus-visible 与 reduced-motion CSS 保留。
- 采用选定图的同一开口标记轮廓，重建为两条闭合 cubic path 的 SVG，无嵌入图片。favicon、前端品牌与 Tauri ICO/PNG 已接线。16/32px 和 ICO 七个尺寸独立从矢量生成并核对；清单在 src/assets/brand/brand-manifest.json。
- 官方 Microsoft Fluent System Icons 20 Regular，本地打包。精确源 commit、哈希与 MIT 正文在 src/assets/icons；无远程图片/字体依赖，没有新 npm 依赖。
- 保留本地健康/桌面实例核验、capability 鉴权 fetch、上传与转写轮询/取消、媒体和字幕、TXT/SRT/JSON 导出、历史、旧摘要回读及取消、模板版本 CRUD、项目聊天归属与 seq、AbortController 与同轮恢复。
- 增加实际原文搜索；引用按钮使用原段的真实 start，原文当前段来自播放时间。无虚构说话人、时长、文件计数或占位导航。
- API 设置在侧栏，地址、模型、password 密钥与请求预算；不选择服务商/模型，不写 localStorage，不自动测试外部服务。GET 不返回密钥，保存后清空输入。
- 每轮调用 preview，原生 HTML dialog 明确展示目的地、模型、问题、模板版本、完整项目段数、source_chunks 与 max_api_calls（请求上界，不是实际次数或费用），以及有限已完成对话和已验证中间归纳/引文的发送范围。不发送音视频或文件路径。Escape 返回编辑并恢复“发送”焦点。
- 提交回传 destination_fingerprint、transcript_digest、analysis_plan_digest。准备预览时锁定问题/角色/模板编辑；返回编辑后更改需要新的 preview 和明确确认。缺少计划摘要的旧服务会被明确拒绝，不能用旧后端验证新 UI 的实际发送。
- chunk_analysis / merge 与真实 level、阶段单位计数显示为当前阶段；未知总量无百分比，saving 不展示伪整体 100%。delta 按 call_index 切换草稿，不混成最终答案。取消等待终止确认；失败只显示受控信息、合法 Retry-After 和手动再确认可能产生费用，不自动重试。

## 验证边界

生产构建 npm run build 通过；现有流过滤/UTF-8 2项、进度合法性2项、批准计划/真实阶段3项共7项通过。测试直接 node 执行以避免本机 node --test 默认子进程的 EPERM；项目是 JSX/JS，未配置独立 TypeScript 类型检查，不能声称 tsc 通过。

实际 Chrome 本机页面使用隔离 Vite QA 配置（4174）及 loopback-only 合成接口（9876）；生产配置仍保持8765鉴权端点。未连接生产后台、未执行ASR或真实API、未输入真实key、未上传私有材料、未构建原生EXE/安装包。

已用页面操作检查：原文搜索、真实播放器引用 seek、角色/模板增删改、每轮确认与Escape焦点、改变角色/问题后新确认、完整计划绑定提交、未配置阻止、媒体失败时原文可读、服务失败历史回读、计数/未知进度、取消待确认与切换离开聊天。1180×790及780×650通过DOM布局边界检查；浏览器视口截图适配器在显式尺寸下有缓存/缩放异常，最终证据用正常浏览器尺寸捕获。reduced-motion 规则已检查，未切换用户OS偏好。Chrome用户扩展有自身错误日志，不归为应用错误；没有清除/修改用户扩展。

截图保存在忽略的 evidence/quiet-folio，正常页、完整计划确认与至少3个异常状态独立保存；截图/合成媒体/本机日志不提交Git。交付说明会提供真实本机路径。

## 隔离 UI 验收复现

已有 Node/Python/Pillow/ffmpeg 即可；无需安装或联网。先生成明确标注的合成视频：

```powershell
python tests/make-quiet-folio-media.py
ffmpeg -hide_banner -loglevel error -loop 1 -framerate 5 -i .runtime/quiet-folio-qa.png -t 45 -c:v libx264 -pix_fmt yuv420p -y .runtime/quiet-folio-qa.mp4
node tests/quiet-folio-fixture.mjs
# 第二个终端
node node_modules/vite/bin/vite.js --config tests/quiet-folio.vite.config.js --configLoader native
```

访问 http://127.0.0.1:9876/__qa 选择场景；它重置且跳到真正应用组件的合成验收页。场景进度延迟只用于固定截图，进度数值来自模拟事件，不进入生产逻辑。完成后停止这两个专用进程。

## 整合注意

主实施线程应将本前端分支整合到匹配的后端固定提交3091d4ad0c2c2c92b903f0e14fc8e9baa9f4596b，再做真实 API 和原生 WebView 验收。本分支不是已验收安装包，且未合并此后端。

最新固定后端3091d4a的 review 已更新为真正“审核”版本2，要求核对事实、依据与结论的一致性，指出矛盾、遗漏和需人工确认的问题。本机合成接口跟随该语义与版本；前端动态采用服务返回的 name，旧历史快照不重写。旧 source-prefix 历史仍明确标注覆盖范围；新 full/full-chunked 的完整处理不保证结论或细节完整。

恢复工作后的补充回归通过：确认 dialog 打开时，已展开模板编辑器的名称、要求与保存按钮均锁定。取消后手动恢复，以及重新载入页面从 seq=0 重放 queued/stage/delta，均保留 cancelling 状态、隐藏 progress 并等待终止确认。没有再次提交分析。SVG/ICO 七个尺寸一致，主要文本颜色组合对比度 4.80–6.42。

无推送、发布、新的外部上传或后端合并。首版不扩展额外动画，保留有意义的阶段活动提示、当前原文高亮、引用定位与克制控件过渡。

## Windows 11 Fluent 增量与本轮证据

复用现有 HTML 控件、React 组件和本地官方 Fluent 图标；没有引入组件框架或新依赖。侧栏突出“导入音视频”和最近文件，主动作明确“开始转写”；选中项目使用竖向标记，标准控件4px、内容面板与对话框8px圆角，文字遵循系统层级。参考 Microsoft 官方 [设计原则](https://learn.microsoft.com/en-us/windows/apps/design/design-principles)、[几何](https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/geometry)、[排版](https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/typography) 与 [NavigationView](https://learn.microsoft.com/en-us/windows/apps/develop/ui/controls/navigationview)。HTML 实现没有伪称原生 WinUI、Mica 或系统窗口边框已完成。

页面自审调整一轮：修复侧栏图标 flex 挤压标签；对话定位到当前轮次的问题与答案起点，避免默认只看到答案末尾。品牌 SVG/ICO 保持选定轮廓与字节不变，32px标记已在桌面截图核对；16px复用已验证资产。

本轮生产构建43模块、292ms通过；直接 node 执行 tests/analysis-stream.test.mjs、tests/progress-view.test.mjs、tests/analysis-consent.test.mjs 共7项通过。1180×790双栏与780×650单栏实际浏览器内容截图、审核v2确认、计数进度、取消待确认与未知总量保存于独立设计交付目录 windows11_fluent_02。DOM scrollWidth 分别1163与763（竖滚动条17px），没有水平溢出；627.8px高的确认框在790px视口内完整显示。浏览器早期截图存在旧帧/缩放异常，已重新同步并替换，最终截图不编辑、不重画。截图只证明浏览器中的合成UI，不能冒称原生桌面EXE截图。

实际操作验证审核角色与v2提示词、单次批准后仅一次模拟提交、Escape焦点返回、原文搜索和15秒播放器定位；计数阶段2/4与未知/取消不显示百分比，减少动画样式已检查，未更改用户系统偏好。无真实APIkey、真实API费用、ASR、Rust/EXE/安装器或长视频准确率验收。历史总计73.008秒的重复素材压力样本和27.565秒公开短视频只证明既有短样本链路，不能证明自然长音频或CER/WER准确率；30分钟/1小时、长片段边界、字幕精度仍待真实验证。
