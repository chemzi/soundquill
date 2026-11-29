## 1. 最小问答闭环

- [x] 1.1 先扩展手动会话服务测试，通过 HTTP 预检、同意绑定、提交和终态读取重现 `seg000227` 与 `seg001229` 错号。接入 `qa` 和 `qa-v1` 单块模式。验证真实原段 ID、时间和正文落盘后可读，并保留历史模板默认路径。
- [x] 1.2 在 `AnalysisPanel.jsx`、`tokens_and_host.css`、`main.jsx` 建立最小抽屉闭环。扩展 `tests/ui-134-browser.mjs` 的隔离服务，以生产 Vite 前端通过问答 UI 真实提交，用 `httpx.MockTransport` 返回模型流。先读回已重锚定的回合，再用胶囊验证合成 WAV/MP4 的真实起点回听及纯文本定位。用引文从第二句或后续阅读卡片开始的原段夹具，断言包含短引文的句子可见并高亮。

## 2. 多轮、兼容与抽屉完整验收

- [x] 2.1 补齐近期历史和多块 map/merge。定向覆盖同会话/跨会话隔离、精确与归一化重锚、无效/重复/超量/全无引文、无依据回答、分块边界及归并范围。用恰近容量及重锚后膨胀的归并夹具核对每次实际发送字节、请求数上限及 `dropped_citations` 持久化。
- [x] 2.2 验证真实 HTTP 地址/来源/计划同意链，覆盖预算拒绝和确认、凭据普通及流式回显、归一化还原合成凭据后在归并前拦截、超时/服务错误、取消、坏 JSON、空正文、失败后无自动生成重试。检查失败回合 SQLite 和终态事件无原始草稿，用 Node 鉴权响应夹具验证生成 POST 返回 401 后提交数仍为一。用合成 SQLite 旧结果测试混合历史、回读及原版本模板严格校验。
- [x] 2.3 完成抽屉提示卡、设置入口、空态、双 Tab、自动增高的 composer、对话滚动、停止、旧回答平铺、时间/纯文本胶囊与 `+N`。删除问答 DOM 的旧区块和渲染路径，更新受影响的 Node 单测。
- [x] 2.4 生产构建浏览器复验。在就绪空态、对话及旧回答视图断言问答 DOM 不含 `.role-section`、`.role-selector`、`SummaryLengthControl` 对应控件、`input[type="range"]`、`.analysis-more`、模板诊断、重型元信息或知识图谱。核对居中空态、未配置及未同意提示和设置跳转、建议点击即发、输入法/换行、发送复位、停止、`+N` 展开、跳转和解码失败后原文仍可见。核对中英、明暗、窄窗、工作流、零横向溢出、零控制台错误和页面异常。对照指定 Opus 原型，从同次通过的构建更新六张 1180×790 PNG 到 `G:\SoundQuill_Builds\ReaderV134-20261129\visual-check`，`01-home-light.png`、`02-home-dark.png`、`03-reader-points.png`、`04-reader-map-tree.png`、`05-qa-drawer-empty.png`（就绪空态）、`06-qa-drawer-chat.png`（含 `+N` 的折叠引文态）。

## 3. 工程验证与 Windows 候选交付

- [x] 3.1 复用指定冻结 Python 运行全量 Python，设置 Node HTTP 测试使用同一 Python 后跑全量 Node，并运行 Rust `desktop_files` 定向测试、Vite 生产构建及 OpenSpec 验证。记录通过、跳过和失败数。执行一位独立高思考审查员的终审，覆盖需求、工程和浏览器截图，修复阻塞后复跑受影响检查。
- [x] 3.2 在 `release/1.3.2-desktop` 创建本地提交。从最新交付提交在 `G:\SoundQuill_Builds\ReaderV134-20261129` 重新冻结后端并生成 `SoundQuill R11 Candidate_1.3.4_x64-setup.exe`，运行 `tests/frozen_smoke.py` 和 7-Zip 测试、解包核对，验证内置前端、后端和通知文件对应最新构建。
- [x] 3.3 记录提交 SHA、测试计数、六张截图的绝对路径及安装包字节数和 SHA-256，保留实际 smoke 和解包证据。确认交付提交、截图与安装包对应同一实现。

## 工程验收

- Python 全量 950 通过、1 跳过、0 失败。Node 全量 243 通过、1 跳过、0 失败。Rust `desktop_files` 3 通过、1 忽略、0 失败，7 项在定向范围之外。Vite 生产构建与 OpenSpec 严格校验通过。
- 隔离 Chrome 对生产前端完成 12 组检查，页面异常、控制台错误及横向溢出为零。HTTP 模拟流走真实预检、提交、SQLite 和事件读取。纯文本定位、WAV 和 MP4 的起点回听及引文原句高亮通过。六张 1180×790 截图已保存到 `visual-check`。
- 独立终审覆盖 Standards、Spec 和截图。复核了最终输出字节上限及历史已核验部分回答的回读，剩余 P0=0、P1=0。用户视觉验收待确认。
- 冻结后端移位、健康版本 1.3.4、合成文本导入、v2 阅读、前端文件和正常退出验证通过。7-Zip 测试及解包核对了冻结后端、8 个前端文件、许可证通知和 NSIS 类型标记。交付提交、截图路径、安装包字节数和 SHA-256 记录在构建目录的 `installer-verification.json` 和 `SHA256SUMS.txt`。
