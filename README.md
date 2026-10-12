# SoundQuill · 听见

Local-first audio and video transcription, subtitles, and summaries for Windows.

## r7 首批长任务修复（源码检查点，尚未打包）

第二批前三项已实现：输入/token/回答字节/响应流/总时限/无数据等待预算贯通到计划和请求；地址、模型与预算持久化，密钥与目的地发送同意只在会话内存。SSE按UTF8、CR/LF/CRLF、多data行和空行边界解析，区分stop/length/异常并保留安全草稿与已核对分块。角色按钮在空输入时一次点击直接按当前全文与模板提交，手写问题保留，设置一次同意后没有每轮弹窗。长文件名两行显示、独立历史滚动，缩放下正文与设置不重叠。

本批66项分析/协议/摘要回归、8项前端流与计划绑定检查、隔离浏览器交互及十组100–200%等效视口检查通过；浏览器测试不代表原生Windows DPI验收。详细范围和剩余项见 [第二批实施决策](openspec/analysis-budget-and-actions-r7.md)。用户已授权后续真实长媒体离线中断/恢复、候选构建与完整报告，这些尚未完成；320kbps代理也未在本批实现。

ASR 已改为逐个20秒分段原子保存，继续失败/取消任务时先核对音轨与来源、模型内容、代码及配置指纹，只补缺失或损坏段。转写不再使用全任务300秒截止；阶段无进展监控仍会停止卡住的所属进程树。界面新增继续入口和旧版本未落盘分段的真实说明。旧 r6 的内存分段无法恢复文字，可复用已有有效音轨重新识别。

本批不包含分析 SSE 预算、一键角色、窗口缩放或320kbps代理。现有安装版未更新。合成/契约回归和一次既有公开短音频复验的范围见 [首批实施决策](openspec/asr-durable-resume-r7.md)；实际长视频、真实GPU中途恢复和安装版仍待验收，不能由短样本结果替代。

## 产品目标

把本地音视频转换为文字、时间轴字幕和结构化摘要，优先保障中文识别质量，让内容成为可以检索和复用的知识资产。默认本地处理。

## 开发状态

最新打包恢复结果见 [v0.1.3-r1 安装器候选说明](deliverables/v0.1.3-r1/安装器候选验收说明.txt)：一次实际重冻结与一次 NSIS 构建已生成候选，解包资源哈希与后台启停检查通过。候选编译基底为 c43d819；真实安装、原生窗口与真实摘要未验收。下方首次 v0.1.3 失败描述保留为历史。

v0.1.3 已实现本地 Ollama 摘要 provider、分块合并、原文引用校验和摘要取消/导出 API；仅受控测试通过，真实 Qwen 摘要尚未验收。PyInstaller 冻结后端中文路径与搬移检查通过；Tauri NSIS 构建失败，尚无 v0.1.3 安装器。构建脚本在预算截止后修正为 G 盘源码暂存和相对 sidecar 路径，尚未重新构建验证。详见 [安装与摘要说明](deliverables/v0.1.3/安装与摘要说明.txt)。旧 v0.1.2 开发入口保留。

v0.1.2 开发包接入桌面所属后端生命周期：Tauri启动Python、验证就绪与实例归属、退出时回收进程树，端口冲突明确失败。入口和依赖见 [桌面开发包说明](deliverables/v0.1.2/桌面开发包说明.txt)。原生GUI仍待验收；尚非独立安装包。

当前修复版本 v0.1.1：限制 Host、每次服务启动的临时访问凭证、可取消的媒体探测、真实切片时间边界校验。修复验证与桌面工具限制见 [本轮验收说明](deliverables/v0.1.1/验收说明.txt)。下列 v0.1.0 描述是已有功能基础，摘要与安装版验收仍未完成。

v0.1.0 已实现可运行的本地转写切片：React/Tailwind 界面 → FastAPI → ffmpeg → 既有 FunASR GPU 环境 → TXT/JSON/SRT。SQLite 保存任务历史，原始媒体支持本地播放和字幕定位。Tauri 2 桌面壳可构建，但 API 仍需由启动脚本单独启动，尚无安装包。

原 HearAI OpenSpec 保留于 [openspec](openspec/product.md)，仍为 Draft；项目改名没有更改架构或降低验收标准。公开短样本通过不能代表 30 分钟中文视频、1 小时课程或整体 MVP 已验收。

## 当前可用

- 导入 MP4/MKV/MOV/MP3/WAV；实际流检测与 16 kHz 单声道音轨提取。
- Nano 转写保留既有本机 CTC 强制对齐器返回的 token 时间戳，生成 SRT/VTT；SenseVoice 无可靠时间戳时只允许文字导出。token 常是汉字，尚未实现词级分词字幕。
- 实际阶段与完成分段计数；取消会停止工作进程。损坏文件、无音轨、空转写、对齐异常不会发布成功导出。
- 原生媒体播放器共用一个时钟，点击字幕定位；所有静态资源本地打包，无 CDN。

## 启动

本机已准备项目隔离依赖与忽略的 `.local-runtime.json`。在仓库目录运行：

```powershell
.\scripts\start.ps1
# 开发桌面壳（需要已有 Rust/MSVC/WebView2）
.\scripts\start.ps1 -Desktop
# 停止本项目 API 前会先取消活动任务
.\scripts\stop.ps1
```

本地网页入口为 `http://127.0.0.1:8765`。v0.1.2桌面开发入口为 `scripts/start-desktop.ps1` 或 `dev-packages/v0.1.2/SoundQuill.exe`，它会自行启动和回收所属API；无需预启动API。若网页服务已运行，先用stop.ps1停止本项目服务，桌面不会接入已占用的端口。调试构建仍位于 `src-tauri/target/debug/soundquill.exe`。

移到其他机器时，先复制 `.local-runtime.example.json` 为 `.local-runtime.json`，填入 API Python、经过验证的 ASR Python、既有模型与 Nano 代码路径。ffmpeg/ffprobe 必须在 PATH。不要把路径配置、媒体、模型、日志提交到仓库。

```powershell
# 下载仅应在磁盘预算确认后执行；以下不会安装模型或改 ASR 环境
uv pip install --python YOUR_API_PYTHON.exe --target .runtime/site-packages --cache-dir .runtime/uv-cache -r requirements-api.lock
npm ci --cache .runtime/npm-cache
npm run build
$env:CARGO_HOME=Join-Path (Get-Location) '.runtime/cargo'
npm run tauri build -- --debug --no-bundle
```

## 验证与交付

见 [HANDOFF](HANDOFF.md)、[用户测试说明](deliverables/v0.1.0/用户测试说明.txt)、[设计决策](docs/decisions.md) 与 [复用及许可边界](docs/reuse.md)。本机实际样本/输出/截图保存在忽略的 `evidence/v0.1.0`，不随代码推送。

```powershell
$env:PYTHONPATH=(Join-Path (Get-Location) '.runtime/site-packages')+';'+(Get-Location)
# 使用 .local-runtime.json 的 api_python
& YOUR_API_PYTHON.exe -B -m pytest -q
# API 启动后；仅使用现有官方 example/zh.mp3，最多600秒
& YOUR_API_PYTHON.exe -B scripts/verify_public_pipeline.py
```

上述 v0.1.0–v0.1.2 记录属于历史状态。v0.1.3 已有本地 Ollama 摘要接口及 NSIS 内部候选，但真实 LLM 推理、桌面 WebView 操作和公开分发许可仍未验收。2026-10-11 的摘要并发修复已完成源代码及24项完整Python回归；原 v0.1.3 安装器不含这次修复。官方 Ollama 便携运行时已隔离安装，qwen3:4b 下载被非公网重定向保护阻止，模型列表为空。不能把部分权重文件当可运行模型。

新授权的项目聊天、模板、真实进度及视觉改版目前处于契约/设计阶段，见 [追加 OpenSpec](openspec/authorized-extension-20261011.md)、[接口契约](docs/analysis-contracts.md) 和 [本轮交付说明](deliverables/v0.1.3-r2/本轮进度与阻塞.txt)。原 Draft 保留，先完成既有摘要真实验收再逐步实现新功能。

Whisper、可靠长音频边界处理、自动清理及原30分钟/1小时验收仍未完成。单文件当前上限 2 GiB，单次提取/ASR 300 秒超时；长期性能目标尚未测试。音视频副本与 PCM 均保存在 `data`，磁盘有限时先使用短公开样本。

当前v0.1.4源增量已实现项目对话/模板/持久流/取消与存储选择。用户已明确改为仅ASR离线、分析采用OpenAI-compatible API；本地LLM方案暂停，APIkey仅会话内存、每轮文字发送明确确认。实际接口见docs/analysis-api-v0.1.4.md，用户说明见deliverables/v0.1.4/功能增量说明.txt；真实API/GUI/新安装包未验收。

独立 01 纸间前端首版已实施：选定 SVG/ICO、阅读与对话布局、原文搜索、模板与 API 设置、完整文字计划确认、真实阶段进度。实际发送要求主实施9752dd长文后端的 analysis_plan_digest；本分支未合并后端。构建与7项JS测试及隔离合成接口的真实浏览器操作通过，未做真实API、原生WebView或新安装器验收。详见 [纸间 UI 交接](docs/quiet-folio-ui.md)。

后续 Windows 11 Fluent 增量已在同一独立分支完成，保留01品牌/布局，优化导航、系统文字、4/8px圆角与键盘焦点。最新匹配后端固定SHA为3091d4ad0c2c2c92b903f0e14fc8e9baa9f4596b（真实“审核”v2、预算契约），没有合并后端。本轮构建及7项JS测试通过，1180×790/780×650合成浏览器截图与交互证据见独立交付windows11_fluent_02；原生窗口与真实模型仍待验收。
后端v0.1.4-r1已实现有界全文分块、层级合并和引用复核，预览/发送新增analysis_plan_digest；前端交接见docs/long-analysis-api-v0.1.4-r1.md，用户说明deliverables/v0.1.4-r1/长文分析增量说明.txt。真实API/GUI/新安装包未验收，临时Ollama已停止。

## v0.1.4-r2 安全与预算修复

本轮只修复后端并更新审核角色，未合并纸间前端或重建安装包。原始 SSE 片段在完整 JSON 解码及会话密钥排查前不持久发布；通过后一次发送本子请求草稿，仍须原文校验。httpx AsyncClient 字节流独立处理取消/120秒总时限，并限制单行150000字节与单请求2MiB解码字节。完整规划计入单块/最终合并64000字节输出提示，新增final_report_budget_bytes并更新管线摘要版本；完整文字批准字段不变。review保持id，名称/正文改为真正审核且版本2，旧历史快照不改。细节与测试见docs/analysis-safety-v0.1.4-r2.md。

## 独立整合候选 v0.1.4-r3

r6已从固定源码2e3bd3716c9c62c166884ca243bb77850e66dd62重新冻结并验证实际DEVNULL字节码。唯一一次公开5.632秒样本完整ASR在32.156秒通过，非空文字、0.78–5.16秒真实CTC时间段、raw/transcript文件与80字节SRT齐全，启动器/基解释器/后台均退出0。随后才构建r6内部NSIS候选，14,411,943字节，SHA256 f1a2c2c0c50c2a8d0154a5e2df150b3727b5aea232911dfec3a67dbe3dfad8c1；提取96载荷、前端、notice及桌面字节与同源构建一致，包内后台就是实测后台。未安装，现装应用/GUI/密钥/数据未动；debug/NotSigned，原生GUI、升级、长音频及真实分析API仍未测。实际产品版本0.1.4，候选标签r6，独立交付目录与TXT见本机工件。

stdin最小对照已证实启动问题：同一既有冻结后台作为控制管道读取者，控制器原样调用其PYZ中的spawn边界；同一无模型worker/外部Python两组各一次、45秒上限。继承stdin时15秒无入口，关闭owner管道后78ms出现；DEVNULL时入口在Popen后154ms出现且owner管道仍开。两组所有进程退出0。源码仅让transcribing使用subprocess.DEVNULL，其他stage维持原stdin策略；真实run_process无模型回归证明owner reader未释放时worker已正常退出，目标套件11项1.70秒通过。未重冻、打包、安装或重新识别，现装版及旧ba3bba4冻结包不含本次修复，后续真实ASR仍待验收。

恢复连接后的一次真实隔离ASR已完成有限验证，结果未通过：同一公开短样本在295.484秒无转写，随后受控退出；没有重复构建/单测或再次提交。实际冻结源码ba3bba4、96项载荷与入口/Popen/PID标记已核验。worker入口只在关闭阶段才出现，比Popen迟294.920秒，随后进入imports即被取消；未达到模型加载或推理，没有raw/transcript/SRT。所属stdin继承与关闭后入口恢复是下一步可检验线索，尚未确认native阻塞函数；不称模型导入死锁或可用ASR版本。具体创建/退出记录和相关后台栈留在本机交接工件，不安装或操作用户窗口。

下一轮后台单独验证授权：在38e67f观测补件上增加显式验收环境开关的定时栈（默认关闭），覆盖冻结后台与ASR worker；添加serializing阶段，结果文件显式刷新。10项针对性回归通过。仅重新冻结隔离后台，再一次既有公开短样本/已有模型，最多300秒；未先打整包或操作现装GUI。最终实际阶段与结果见本机独立验收工件，不能提前称ASR成功。

后续源码可观察性补件（尚未重打安装包）：每个任务的 `process-events.jsonl` 刷新保存创建前、Popen返回及PID、启动失败类别和退出原因/退出码；不记录argv、环境、配置、文本或密钥。ASR创建前显示“正在启动本地转写”，创建成功后才进入transcribing。`asr_entry.json` 在argparse、配置检查和重型导入之前写时间/PID，既有阶段文件也显式刷新。8项针对性测试及43模块前端构建通过。唯一一次120秒上限无模型导入诊断在55.72秒正常退出，torch约10.92秒、funasr约41.09秒；定时栈显示包递归导入与Transformers导入结构遍历有进展，不能称funasr死锁。未新跑ASR或安装/操作用户窗口；旧r5的300秒无结果失败证据保留，根因尚未确认。

r5候选仅修复冻结进程创建外部ASR Python时的DLL搜索继承：创建前临时恢复标准目录、finally恢复冻结父进程原目录；统一进程创建锁，子环境只移除包内搜索路径和PyInstaller内部标志，不改系统PATH/注册表/DLL。原r5唯一一次300秒公开短样本测试未完成、无worker阶段结果，已停止；不能称可用ASR版本或原GUI首次失败已修。

后续r4候选改进启动诊断与恢复：默认配置缺失时，只复用已验证的本机ASR路径并保存非秘密配置；已有有效/无效配置均不悄悄覆盖。首次失败的具体触发尚未复原。启动阶段、错误类别和退出码落盘为分类JSONL，不记录API密钥、请求头、token、配置全文或私人文本；未就绪时可重新检测，健康后台保持原进程。没有更改安装身份或模型迁移。

后端3091d4与Fluent前端10c6eb在既有独立工作树的候选分支整合；原生产主树仍保留3091d4。主树合入动作被自动审批拒绝，因此本候选只用于本机审阅/验证，不表示生产已更新。DeepSeek非秘密地址与模型名可作为设置草稿，API Key仍由用户应用内输入，保存前不配置、不发起请求。详情见[整合候选](docs/integrated-candidate-v0.1.4-r3.md)。

2026-10-12 已从固定源码bbc4f97完成离线NSIS安装候选（应用0.1.4、候选v0.1.4-r3 Fluent02），14,405,575字节；解包95个后台文件、前端dist和478个notice文件与构建记录一致。真实冻结后台启动/鉴权/审核v2/历史公开样本媒体及导出/Range/正常退出通过。未自动安装、未输入Key或真实API调用；界面工具无法加载策略，原生GUI及安装流程尚未验收。候选仍限本机内部测试，许可与长音视频准确率限制保留。

2026-10-12 r7审阅补修：已验证map在任何可取消阶段回调前写入SQLite，execute全边界异常与重启恢复均保留部分结果；聚合部分结果32MiB保护，全文结论仍仅在最终校验后发布。终态超过64KiB改为文档引用，前端以40MiB有界GET核验同一generation身份并取回完整持久化结果，旧版过大事件也可恢复；先解锁操作，不重复提交。6项针对性Python通过（真实进程退出/重启1项），1项Node边界通过，前端构建通过；两种合成浏览器场景均显示8块/480045字符部分结果，角色按钮可用、只提交1次。原66项及首批40项未重跑。冻结脚本新增显式非秘密engine hints源选项，缺失即失败、不读取现装配置。

长音轨实际为6010.206625秒/301块，容器视频15749.333秒，AAC音轨约84kbps；未做无意义320kbps代理。初次完成3块后Windows原生0xC0000005，同一失败20秒片段的原算子/同步诊断尚未成功；等价RMSNorm实验无效已撤回，不能声称完整ASR、准确率、安装器或原生GUI验收完成。私有媒体与转写仅本机，已有r6/生产树未改。本轮只记录技术统计，不上传私有结果。

同一失败20秒片段关闭额外周期栈/CUDA同步诊断后，原模型/权重/算子真实完成，55.313秒退出0、1块/98字符，私有结果留本机。这只提示诊断环境关联，尚未确定原生故障根因；完整音轨续测改用默认关闭额外栈诊断方式，保留既有三块，后续完整验收另行记录。

r7候选版本明确为0.1.4-r7：前端包、锁文件、Cargo、Tauri与API health版本同步，窗口标题含“r7验收候选”；数据目录继续复用原位置。完整音轨验收的ASR worker/checkpoint字节与88f7c90保持一致，本次仅版本标识，不重新跑推理或整套测试。待长音轨通过后才冻结并构建安装器，不自动安装。

候选核心版本修正为0.1.5-r7，以在SemVer排序上高于现装0.1.4；r7窗口标识、数据目录、ASR worker与所有运行逻辑保持一致。旧0.1.4-r7版本标识提交仅作为开发检查点，最终安装器使用0.1.5-r7，仍未安装。
