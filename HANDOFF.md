# SoundQuill v0.1.0 — 2026-10-11

## r7 首批长任务修复 · 2026-10-12（当前源码检查点）

新增来源/模型/代码绑定的分段检查点、原子写入与Windows共享冲突有限重试、缺失段恢复、有效音轨复用、按阶段进展监控、取消所属进程树、继续任务API及界面。并发继续请求只允许一个进入队列，旧诊断归档，过时进度和其他attempt的结果不得发布。冻结脚本补入检查点模块，但本批没有冻结、安装器或安装动作。已安装 r6 没有改变。

此前公开短样本首次在模型加载前因Windows阶段文件共享冲突退出，已保留失败证据并修复。修复后一次实际Nano公开短样本通过：5.632秒媒体，58.636秒总耗时，文本“开放时间早上九点至下午五点。”，真实CTC字幕0.78–5.16秒，四类导出与一个落盘分段；probe/extract/ASR退出均为0。耗时不是优化基准。前端构建通过。最终40项pytest通过，19.08秒；受限沙箱的taskkill拒绝已保留证据，真实合成进程树检查在授权宿主环境完成。未调用外部API、读取密钥、重跑用户长视频或操控用户GUI。

下一批再做2MiB SSE与可持久化预算、一键角色、DPI/窄窗布局、320kbps代理。当前startup阶段无进展180秒/分段阶段120秒；它们是看门狗阈值，不是全任务时长上限。真实长音频、真实GPU中断恢复/取消和新冻结载荷尚未验收。详见openspec/asr-durable-resume-r7.md。

最新状态是下方 v0.1.3-r1 补充；历史记录的测试范围和“无阻塞”结论不能代替本轮验收。

## v0.1.3-r1 打包恢复

新15分钟预算内，许可预检限定Windows目标后完成一次实际重冻结及一次NSIS构建；候选14,315,253字节，SHA256为4be6b741432da7018ba6ed9c3baa88979f4cc8f9e10b41979f3cdaacc3fd1849，实际构建提交c43d81952edd4c08712349c8082fb19422b4a227。没有第二次构建。

原自动finish因新增4个Tauri schema拒绝，记录仍保留。独立资产比对证明原源码、配置、冻结载荷及许可资源未变；解包94个后端文件、前端与461个许可文件逐项哈希一致；桌面EXE只差官方UNK→NSS三字节安装类型标记。修正来源工具仅忽略已确认生成schema目录，后续构建缓存使用官方useLocalToolsDir；没有以修正后提交重新编译或重贴候选版本。

解包后端中文路径搬移、用户目录写入、启动/退出通过，不代表真实安装或桌面窗口验收。没有运行安装器、改注册表/默认应用/OS安全/持久服务，也没有干扰用户测试的原生窗口。

许可保守清单279组件已携带；7组件缓存缺正文、MPL源提供义务、微软运行库/NSIS嵌入组件及应用自有许可尚需分发审查。Ollama/Qwen下载审批方案已单列.txt：qwen3:4b Q4_K_M模型约2.5GB，Ollama程序另需至少4GB安装空间，G盘建议预留12–15GB。未下载运行时或模型，真实摘要仍未跑。C盘额外NSIS工具缓存7,168,591字节因无效环境变量产生，已复制到G盘未来工具目录，未移动或删除C原文件。C/G/H最终约18.45/376.01/19.96GiB。

细节及私有上传清单见deliverables/v0.1.3-r1，实际证据为忽略的evidence/v0.1.3/retry/installer_artifact_review.json与unpacked_backend_smoke.json。

## v0.1.3（2026-10-11）本轮实际结果

新增 Ollama 本地 API provider（仅 127.0.0.1:11434，禁用环境代理/云端模型）、分块→合并、逐引用验证原文和源分段时间、摘要 md/json 导出及取消。摘要由独立 API-Python 工作进程运行，与 ASR 共用串行资源锁；不把引用存在当成结论正确。真实 Ollama、模型推理和摘要质量未测，服务当前不存在。

16 项 pytest（4 项新摘要契约加 12 项现有契约）通过，4.36 秒；新增 Rust 就绪父进程异常退出→立即回收后代测试通过，0.68 秒。冻结后端在临时中文/空格路径搬移后启动、读取用户目录配置、数据写入用户目录、正常关闭均通过；无 GPU 推理。完整桌面摘要操作、摘要 API 生命周期集成、安装后启动仍待验收。

PyInstaller 6.22.3 onedir 在新 G 盘目录完成，94 文件/27,474,828 字节。NSIS 构建因 tauri-utils 对 Windows 绝对资源路径剥离盘符失败，无安装器。20 分钟预算于 10:46:45 UTC 截止；此后只修脚本/整理交付，不重建不补测。脚本改为 G 盘暂存源码、相对资源路径，并要求先重建前端再冻结；这些截止后脚本修改未执行，既有冻结工件不代表最终提交全量代码。原有 v0.1.2 EXE未替换。

C/G/H 剩余 18.72/376.28/19.96 GiB；G盘本轮约增加 4.55 GiB，主要为复制的 Rust 缓存，C盘未观察明显下降。未下载 ASR/LLM 模型、未改全局配置、未使用私人媒体或停止用户桌面实例。

最小下一步：有限预算下重冻结并重跑 NSIS，核对完整载荷/许可证、安装后生命周期及中文路径；随后由用户决定是否安装 Ollama 与 qwen3:4b。详见版本 .txt 和本地忽略的 evidence/v0.1.3。旧段落为历史结果，当前状态以此节为准。

首个本地转写切片已实现并在公开短视频上验证。原 HearAI Draft OpenSpec 原文保留，仅注明改名为 SoundQuill。不是完整 MVP、Phase1 长视频验收或 Phase3 安装版交付。代码只做本地提交，本轮不推送。

## 已落地

| 文件/目录 | 实际功能 |
|---|---|
| `backend/app.py` | Loopback API，上传，SQLite 任务历史，ffprobe/ffmpeg，排队、错误、取消、完成后导出；启动时将中断任务标记失败 |
| `backend/asr_worker.py` | 复用既有 FunASR/Nano/SenseVoice；独立可取消 GPU 工作进程；禁用下载、更新、安装与联网 |
| `backend/transcript.py` | 真实 token 对齐校验、分段偏移、TXT/JSON/SRT/VTT；缺少可靠时间时禁止 SRT，空转写不发布导出 |
| `src` | React/Tailwind 本地工作台，选择/拖放、真实阶段/分段计数、历史、播放/字幕定位/下载 |
| `src-tauri` | 最小 Tauri2 桌面壳，核心权限；调试 EXE 可构建，后台仍单独启动 |
| `scripts` / `tests` | 启停服务、公开样本端到端复验、接口/字幕契约测试 |
| `openspec` / `docs` | 原设计、实现决策、复用与许可证据 |
| `deliverables/v0.1.0/用户测试说明.txt` | 用户打开、测试、停止与限制说明 |

## 本机环境

RTX 3070 Ti Laptop GPU，8 GiB VRAM，NVIDIA 驱动556.12。nvidia-smi 显示支持CUDA12.5，已装nvcc13.0不代表驱动完整支持13.0。
API 使用既有Python3.10.7加项目私有依赖目录；ASR 使用已有Python3.12.13环境、FunASR1.3.14、torch2.13.0+cu126。没有改全局Python/ASR依赖，也没有下载模型。现有模型缓存的精确hub版本尚未建立，JSON如实标记 `local-cache-revision-unverified`，记录config/adapter哈希。

依赖精确锁定：`requirements-api.lock`、`package-lock.json`、`src-tauri/Cargo.lock`。API/npm/Cargo缓存隔离于 `.runtime`。本机路径只存在于忽略的配置和证据目录。Phase0原始报告保留在上级版本目录。

构建后剩余：C 19.86 GiB，G 380.83 GiB，H 19.96 GiB（是检查时快照）。模型不复制。源媒体副本+16kHz单声道PCM会占用额外空间；PCM约1.92 MB/分钟。长视频前应先选空间充足的项目/数据位置。

## 实际通过

- 7 项 pytest：真实时间戳与SRT往返、缺少时间戳禁用字幕、空/错配转写、坏扩展名/空上传/外来Origin拒绝、损坏媒体无导出、重启中断任务恢复、缺配置拒绝。最新耗时5.36秒；使用独立临时数据目录。
- `npm run build`：Vite8.3.4成功，静态资源本地打包。
- `cargo check --locked`：通过。
- `npm run tauri build -- --debug --no-bundle`：通过；调试EXE 13,000,704字节。实际启动进程并观察Responding=True；未完成桌面WebView内容交互QA。
- 两次公开端到端运行：第一次28.67秒，最新55.54秒；合计84.21秒，低于600秒短样本测试预算。最新与Rust构建并行，不作为纯模型性能基准。
- 最新三项端到端均通过：公开视频→真实Nano→实际TXT/SRT/JSON；无音轨失败/禁用导出；实际ASR工作进程处理中取消/禁用导出。
- 浏览器交互QA：选择历史完成任务后下载链接可用，点击字幕后媒体currentTime=1.07494秒、paused=false、readyState=4；当前字幕高亮且播放器显示中文字幕。截图是实际结果界面。

公开音源：[SenseVoiceSmall example/zh.mp3](https://huggingface.co/FunAudioLLM/SenseVoiceSmall/blob/main/example/zh.mp3)。本轮以纯色画面配该音频生成测试MP4，AAC重编码，所以不与Phase0原WAV直接比较。

最新成功任务：`cb0e4d93d64f48a7b3766bff6e9ce7dc`，提取PCM5.632秒；整条处理52.24秒，模型加载17.31秒，推理2.67秒；PyTorch峰值分配3379.43 MiB、预留3460 MiB。该指标不是整卡总显存峰值。输出“开放时间早上九点至下午五点。”，SRT实际cue为00:00:00,780至00:00:05,160。JSON保留低分token，不伪造整段confidence；本样本未测CER/WER。

本机证据（Git忽略）：`evidence/v0.1.0/pipeline_result.json`、`verification_summary.json`、`actual.txt/srt/json`、`ui_result.jpg`。首次结果任务保留在本地SQLite/任务目录。

## 已修复的执行问题

Vite默认配置加载器误读Tailwind原生模块：切换官方native配置加载方式后构建通过。首次Cargo检查缺图标：添加原创图标后检查及EXE构建通过。沙箱拒绝停止已在批准环境中启动的API：核验归属后在同一批准环境重启；没有停止其他程序。后续停止脚本校验PID与启动时间，先取消活动任务。

停止脚本曾因PowerShell自动将ISO日期转为DateTime而误拒绝归属；改用UTC ticks后实际启停/健康检查通过。缺配置曾把空路径当当前目录存在；修正后新增测试通过。

## 未测试、未实现及下一步

1. 未验收30分钟中文视频、长时间戳连续性、边界漏字/重复、专业词准确率和10分钟性能目标。当前20秒无重叠切片可能切词；优先加成熟VAD/边界策略，并用用户授权或公开长样本验证。
2. 桌面进程启动已观察，桌面WebView中的上传、下载、播放器与关闭/后台退出尚需QA。集成受控后台生命周期与离线打包后才能称Phase3交付；关窗口当前不关API。
3. SenseVoice通过Phase0短样本；本轮完整媒体/界面路径只测Nano。SenseVoice全文字无字幕退化仅做契约测试，未做本轮GPU端到端。
4. Ollama不存在，摘要/章节/Qwen、Whisper、知识库未实现；失败/取消/空输出没有调用摘要。
5. 磁盘配额、自动清理、删除历史、重试/恢复、长文件上传中取消、模型获取向导尚未实现。API单文件2GiB、提取/ASR各300秒超时为当前原型限制。
6. 精确模型revision/权重digest、依赖SBOM/许可证文本、安装器分发许可与应用自有许可证尚需完成。现有模型、ffmpeg和第三方代码均不打包；详见docs/reuse.md。

没有已知阻止当前短样本路径运行的阻塞。最小下一步为桌面内实际操作QA及后台启停整合；随后处理长音频边界并按原Phase1验收，不直接跳到摘要或伪UI进度。

## v0.1.1 修复补充

任意 Host/无 Origin 可读私有 API 的报告已通过 TrustedHost、每启动内存 capability、Origin/bootstrap 请求及所有私有路由鉴权修复。HTML 媒体/VTT 用精确文件路由查询凭证，下载通过鉴权 fetch/Blob；应用访问日志关闭。不改变账户、OS或网络权限，不持久化凭证。独立审查发现401缺CORS的跨源重连回归，随后移为Host→CORS→认证并复验，授权API修复 bounded outcome 为 fixed；没有复现完整浏览器DNS重绑定攻击，也不覆盖同用户恶意程序或XSS。

ffprobe 纳入受控取消进程；预取消任务不访问配置或探测，终止等待子进程退出。时间戳声明真实来源/单位，Nano为既有本机CTC强制对齐，SenseVoice无单位/时间数据时只留文字。每个分片记录实际PCM长度，验证本地边界与全局输出顺序；不排序/裁切修补。词级分词字幕、VAD和自然长音频边界处理仍未实现。

最终12项pytest全部通过13.16秒，独立复验12.15秒；有效隔离配置下真实ffprobe损坏文件失败、受控子进程cancel/shutdown退出、两个真实uvicorn进程重启与持久历史/旧凭证失效均得到覆盖。前端构建和利用已有缓存离线增量重建调试EXE通过；未生成安装包。Tauri包版本仍0.1.0，API/schema为0.1.1。

修复后73.008秒公开短音重复13次的合成压力测试成功：处理57.705秒，整套61秒，加载15.146秒，推理12.302秒；PyTorch峰值分配3495.081 MiB、预留3632 MiB，整卡采样峰值7915 MiB含其他应用。4/4切片、13cue、187token，TXT/SRT/JSON一致，5项异常/取消检查通过。此测试不是CER/WER、自然长中文准确率或30分钟性能验收；20秒切片仍切断句子。

实际浏览器从文件选择控件导入公开短视频后27.565秒完成，媒体播放、字幕定位/高亮/画面字幕通过；长结果三个真实下载文件与API导出字节相同，一分钟后cue定位通过。Native CUA不可用且node_repl/Sky未暴露，因此桌面WebView QA仍blocked，不能将网页截图当桌面证据。后台生命周期/独立安装器未交付。

Ollama命令/服务不存在；现有Nano的Qwen3-0.6B内部组件及transformers/torch仅为后续摘要实验候选，不是已验证摘要服务。本轮未安装新依赖或模型、未改全局环境、未扫描私人媒体。版本说明、证据位置与最小下一步见 [v0.1.1验收说明](deliverables/v0.1.1/验收说明.txt)。原Phase0与历史证据保留；修复后记录在忽略的 evidence/v0.1.1/after_audit。

## v0.1.2 生命周期与开发包

最终完整Python套件18 passed，19.70秒；Rust监督模块2项21.09秒，另1项实际配置/真实后端启动、冲突与重启3.62秒通过。最终Vite和调试EXE构建成功。C盘空闲从本轮19.68降至18.70GiB，缓存增长超过初估，不继续安装冻结工具；变化含其他应用，不能视作项目精确独占增量。

Tauri setup启动已有Python的受管backend，stdin握手在Windows Job Object登记后才允许绑定端口/创建后代；backend.desktop预绑定loopback socket，端口占用即错误退出，不复用未知服务。真实ASGI启动/配置检查后通过所属stdout返回实例标识，前端核验健康响应一致，再获取既有临时会话凭证。实例标识仅用于归属核验，不是访问密钥；API的Host/Origin/每启动capability保护保留。

ExitRequested/Exit回调发送shutdown，Python执行现有lifespan取消/等待；stdin EOF也触发退出。20秒回收上限后终止本次后端，关闭Windows Job Object回收所有所属后代。正常窗口关闭接线经过编译和同一监督模块测试，原生窗口操作仍未测。

5项新增Python生命周期集成测试通过12.74秒；完整测试与最终构建结果见v0.1.2证据。关闭中任务采用真实API/工作线程与受控慢probe子进程，未声称GPU worker全部后代实测；完成任务恢复使用此前真实公开Nano任务复制到隔离数据目录，重启前后媒体及四种导出SHA相同、Range通过，不重新推理。2项Rust测试证明受控后代退出且无关进程存活、早退、启动超时、连续启停，耗时21.11秒。

本机实际Nano model.py:726–732确认最终文本CTC target、forced_align及6*10/1000秒换算；utils.py返回帧索引区间。CPU合成CTC回归通过：帧1–3/4–6换算0.06–0.18/0.24–0.36秒；不是完整声学对齐准确率或CTC head完整性检查。worker把声明绑定到三份已审阅源码SHA，变化则停止，不沿用旧来源/单位。

开发入口为dev-packages/v0.1.2/SoundQuill.exe，仍依赖项目代码、已有API Python/私有依赖、ffmpeg和外部ASR环境/模型。package-dev.ps1复制入口并生成固定commit、EXE SHA和依赖锁SHA清单，模型不嵌包。只新增对既有缓存serde/serde_json/windows-sys的直接引用，未下载依赖。PyInstaller/tauri-plugin-shell冻结链未安装，本轮不生成NSIS/MSI或声称独立安装包；后续使用官方PyInstaller onedir→Tauri externalBin路线，避免onefile临时解压和自制安装器。

当前原生工具阻塞证据：CUA apps为空、listWindows未提供；可用IAB/Chrome接口，但无node_repl/Sky工具。不是OS权限拒绝，未绕过。Ollama/摘要情况沿用v0.1.1核验，不下载LLM。详见 [桌面开发包说明](deliverables/v0.1.2/桌面开发包说明.txt)。

## 2026-10-11 v0.1.3-r2 源码修复、安装及模型阻塞

以上“未安装Ollama/未实现摘要”是历史状态。本轮按用户新增授权安装官方Ollama0.40.3便携ZIP，公开SHA256匹配，运行时、模型目录、临时profile在G盘，云功能关闭、loopback监听、无持久服务或全局环境修改。qwen3:4b Q4_K_M仍未成为可运行模型：官方pull被非公网重定向保护阻止，tags为空，部分文件合计2,497,281,415字节。未调用真实LLM，未做摘要显存/速度基准，原1小时课程验收未通过。

同一job摘要并发登记P2先复现：两个并发POST都200。新增注册锁使检查/归属登记/线程启动原子化，并使取消绑定登记的worker；受控并发测试验证200+409、仅一个worker、取消无结果文件/不可导出，完成及再生成控制通过。修复后目标套件18 passed/3.18秒，完整Python套件24 passed/22.29秒。这些测试使用合成转写及受控工作器，不能作为真实模型输出质量证据。

原安装器来源c43d81952edd4c08712349c8082fb19422b4a227，14,315,253字节，SHA256 4be6b741432da7018ba6ed9c3baa88979f4cc8f9e10b41979f3cdaacc3fd1849；构建后工具/文档修复4cce35b是另一个版本边界。原自动finish因四份生成schema新增拒绝，marker仍building，原证据保留；独立有限工件核查通过不等于自动gate通过。此次新并发修复尚未重建安装器。旧候选已按用户授权以/S /NS装入G盘独立内部目录，安装退出0、桌面EXE与原捆绑SHA一致、94后台文件及461notice匹配，既有配置+隔离空数据后台启动/health/stdio shutdown退出0通过；未运行旧候选摘要。无SoundQuill自启动Run值、未创建快捷方式，原生WebView实际操作仍未验收。

许可补件15份正文：七个Rust组件8份精确上游许可及7份原生/工具条款，另附版本/来源/哈希及67项冻结原生文件核查。原安装器未被偷偷改写。43项UCRT/API-set来自Codex捆绑bin，公开再分发来源未确认；需补件纳入交付、MPL源代码方案、VC/UCRT授予来源及产品许可决策。仅内部验证，不声称可公开发布。

只读网络证据：失败域名解析198.18.0.141，Mihomo接口DNS198.18.0.2，Clash/Mihomo进程在运行，HTTP/HTTPS代理环境为本机7897。未读订阅/凭据或改配置；与fake-IP原因相符但具体规则/归因未证实。由用户在已有网络工具中确认并采用官方支持的真实公网解析方案后，再重试同一官方pull；不关闭Ollama保护、不换端点规避。

新增聊天/模板/真实进度约定已追加OpenSpec与docs/analysis-contracts.md；未实施新API/UI，不伪称模型完成。下一步：用户处理网络解析 → 完成同一官方模型下载及digest确认 → 已有真实公开转写的摘要推理/来源导出/显存测试；含并发修复的新安装工件需要明确版本及重新来源/安装核验。视觉设计读取历史真实浏览器截图evidence/v0.1.0/ui_result.jpg、src/main.jsx、src/style.css和旧icons，旧logo已否决，原生截图暂无；窗口1180×790、最小780×650，本地资源/CSP/受管后端边界保留。

本轮详情见 deliverables/v0.1.3-r2/*.txt；本机完整证据在忽略的evidence/v0.1.3/license-review。未推送远端，不上传媒体/转写/模型/本机日志，不改全局环境。

## v0.1.4功能增量与用户架构变更

最新独立前端增量：Windows 11 Fluent 外观已在原01纸间分支实现，未改选定SVG/ICO、未换技术栈，系统字体与14/12px层级、导航选中标记、4/8px圆角、导入/开始转写清晰入口；对话保持当前轮次问题可读。后端3091d4ad0c2c2c92b903f0e14fc8e9baa9f4596b只读作为匹配契约，review实际是审核v2，本机合成接口已跟随语义/版本与64000字节最终报告预算。构建43模块292ms和7项JS测试通过，真实Chrome内容1180×790/780×650截图、审核确认与计数/未知/取消交互证据在独立设计交付windows11_fluent_02。没有后端合并、真实API/ASR、原生桌面/安装器验收或外部上传，详见docs/quiet-folio-ui.md。下段为前版历史交接，最新审核语义与截图记录以本段及文档为准。

独立 01 纸间前端首版交接：前端/品牌/必要UI测试已完成，来源f126bb，读取9752dd固定长文契约并回传analysis_plan_digest，未合并或修改后端。真实Chrome页面用合成媒体/loopback模拟接口验收，至少3个异常状态截图保留本机，生产构建与7项JS测试通过；恢复后模板编辑锁定与取消事件重放补充回归通过。原生WebView、真实服务/模型、APIkey、EXE/安装器仍未验收；主实施需要整合到9752dd或其后续匹配后端再实测。具体行为、资产许可、证据与边界见docs/quiet-folio-ui.md。review动态显示服务name，固定契约为“复习”；主实施更新真正“审核”正文/版本后随返回自动显示，不只改标签。
仅ASR离线；分析统一OpenAI-compatible API、用户配置baseURL/model和内存key、每轮确认目的地及文字范围、不传音视频。聊天/四角色/模板CRUD、持久流和取消已实现；真实API/GUI未跑，长文全文分块仍缺。稳定接口docs/analysis-api-v0.1.4.md；视觉01纸间已查看，六个前端文件收拢待独立视觉接续。旧c43安装器不含0fa8并发修复和v0.1.4，本轮不重新标记或构建安装器。仅CPU/mock回归；测试证据evidence/v0.1.4。新文件存储G，索引/对话仍现有DATA，不迁移旧历史。

## v0.1.4-r1长文后端
全文分块→层级合并→原引用复核已实现，单段切文字保留原时间范围；实际UTF8消息预算，25万字符/128块明确限额，超限拒绝不截断。POST turns新增必需analysis_plan_digest；前端未改，01纸间分支适配docs/long-analysis-api-v0.1.4-r1.md。429等不自动重试收费请求，取消/恢复/模板历史预算计划覆盖mock。Ollama归属验证停止证据evidence/v0.1.4/ollama_stop.json，未卸载/删残留。未真实外发API；key只安全UI内存输入，不在聊天发送。旧安装器不能称最新；待UI合并/独立审查后再单次构建，公开许可阻塞保留。

## v0.1.4-r2 安全与预算修复

r6有限真实可用性验证完成：构建来源固定2e3bd3716c9c62c166884ca243bb77850e66dd62，冻结代码验证ASR stdin=DEVNULL及早期入口/Popen/PID/serialize标记。只跑一次原公开5.632秒媒体，32.156秒完成；非空可读文字、单段0.78–5.16真实CTC时间戳、raw3184字节/transcript6122字节/SRT80字节验证通过。阶段采样约1秒imports、17.8秒model_loading、28秒chunk_inference、30.6秒worker completed；快速chunk_completed/serializing未分别采到，实际结果文件证明序列化完成，未伪造时刻。所有保留子进程句柄及分类退出记录均0，后台正常关闭；未重复无关测试或无模型对照。

真实ASR通过后才构建独立r6 NSIS内部候选，14,411,943字节，SHA256 f1a2c2c0c50c2a8d0154a5e2df150b3727b5aea232911dfec3a67dbe3dfad8c1。离线复用官方既有工具/依赖；独立复制编译缓存，不复用旧desktop exe硬链接，旧r3/r4/r5 installer哈希保持。源码/资源provenance、96解包载荷、前端dist、notice与标准NSS戳一致，包内后台逐字节等于此次实测后台。源码构建SHA仍2e3，后续仅文档提交不重标安装器。交付安装器/TXT/公开转写/时间戳/SRT/manifest在本机醒目r6目录；完整原始证据保留。未运行安装器/部署/上传/推送/模型下载或分析API，不动用户GUI/密钥/数据/系统设置。产品版本0.1.4、r6候选标签，debug/NotSigned、已有本机ASR环境依赖；原生GUI/现装升级/长音视频/综合准确率/真实API/公开再分发及旧首次GUI失败触发仍未验收。

stdin对照及源码修复：恢复后先确认无已有stdin对照工件/进程，使用ba3bba4既有冻结exe与同一个无模型worker，两组各一次且各45秒上限；不经过API，真实backend读取控制pipe，控制器从PYZ提取原样external_process边界并按同一DLL目录/工作目录创建worker。此机制对照不等于冻结backend的API任务调度或ASR验收。继承组15秒无入口，关闭owner writer后78ms入口；DEVNULL组入口在Popen返回后154ms出现、仍未关闭owner。两组后台/venv启动器/基解释器均退出0（完整PID仅在本机证据）。Popen持有venv启动器process handle，实际Python基进程另有PID/handle；不表示重复worker。两个原stdin句柄对应同一底层owner管道，DEVNULL解除共享。

仅在对照证实后修改app.run_process：transcribing的stdin=DEVNULL，其他stage仍None；无交互ASR只需文件参数，不读取所属生命周期管道。追加真实Windows管道回归，使用已有外部Python和无模型脚本，owner reader仍阻塞时worker完成并退出0，证明是实际执行行为而非只断言mock参数。目标套件11 passed/1.70秒。无依赖/系统设置/用户GUI/Key改动，无模型/推理/API/完整转写重跑，无打包或安装。源码修复尚未进入原冻结包；本机stdin-boundary-ab包含原始events/result、输出和两层进程退出证据，未提交日志/个人路径。

恢复连接后的单次ASR结论：没有遗留进程/旧提交后，复用已完成ba3bba4冻结产物，来源/96载荷/实际early-entry与Popen/PID/serializing模块门禁通过，未重建或重复已过单测。公开短样本295.484秒无结果，受控退出；worker入口延迟294.920秒、仅在关闭阶段出现，随后imports、208ms内取消，没有进入模型加载/推理/序列化。后台栈在run_process监控子进程，control线程读取owner stdin；启动器和基解释器真实创建已证实。全部测试进程结束，基解释器退出码未留存但PID清理后不存在；没有SRT/时间戳验收。下一步建议仅无模型、同形stdin与DEVNULL启动对照，未执行或改依赖，不再自动延长ASR。本机报告包含到限与收尾阶段区别、公开样本哈希、实际命令行与access violation官方解释；日志和个人路径未入Git。冻结来源固定ba3bba4，后续仅文档提交不能把EXE重标为新源码。

后续一次后台端到端授权：38e67f之后只补默认关闭的SOUNDQUILL_ASR_TRACE_STACK诊断开关，冻结后台/worker在明确指定的本次隔离目录保存20秒周期栈，结束时取消并释放；worker新增serializing阶段并刷新结果文件。10项针对性回归通过。后台重新冻结到独立目录，不打完整安装器；同一公开短样本/已有模型最多300秒只跑一次，失败按确切阶段/栈停止。旧无模型诊断的Windows异常报告需按线程、后续阶段与退出0解释，不更换依赖；结果与固定源码/产物门禁在本机交接，不提前声称可用。

2026-10-12 r5之后的源码可观察性补件：新增任务目录分类创建/PID/退出日志，仅固定字段、flush+fsync；Popen创建失败不再提前显示transcribing，成功后再持久化该阶段。额外状态保存失败会回收刚创建的子进程。worker早期入口在argparse等导入之前落盘，阶段文件带PID并刷新。8项针对性回归5.53秒通过，43模块前端构建1.18秒通过；未构建完整安装包或修改现装应用。

按新增有限授权，唯一一次120秒上限无模型导入诊断复用r5冻结运行库和现有外部Python，使用更新入口与创建日志、非缓冲输出、20秒周期faulthandler，仅对自建进程。全部imports完成，子进程55.719秒退出0，torch10.921秒、funasr41.093秒；20/40秒栈分别经过FunASR递归训练模块导入/Torch FSDP和Transformers.create_import_structure_from_path，持续前进而非同一函数永久阻塞。栈文件另有Windows access violation记录，随后导入完成且正常退出，不能据此称已崩溃或确认原生根因。旧r5无入口记录根因仍未复原。未运行模型/推理/新ASR、下载、系统配置修改、真实API、安装、上传或用户GUI/密钥操作。

下一轮只规划：使用此源码冻结后台（先不打整包），一次同一公开短样本，以created/PID→asr_entry→imports_complete→model_loading/loaded→chunk→输出的真实边界定位；仍须新一轮明确授权及有限上限。阶段断点决定后续范围，不再盲加长导入测试。具体PID/栈/环境允许字段仅在忽略的本机import-boundary-120s证据中，不提交日志或个人路径。

r5独立修复：r4的180秒公开短样本停在transcribing且无阶段结果；短探针冻结DLL搜索两次卡torch导入，标准搜索8.671秒完成且CUDA可用。按官方PyInstallerWindows方法暂时清理父进程DLL目录后创建外部程序，finally还原，并串行所有本边界的外部/打包 helper 创建。只清理子环境包内路径/内部标志，现有ASR环境、模型和当前用户窗口不变。新增无文本ASR阶段记录。准确工件SHA、一次5分钟上限公开样本结果及边界见r5 TXT；不能把ASR兼容改进等同于原GUI首次退出根因已复原。

r4独立候选修复范围：已证实配置有效但用户重开的GUI仍无后台，根因尚未复原，不声称首次失败已修。保留原因分类、持久脱敏阶段/退出码日志，增加失败后受管重试；原生状态Mutex串行两次重试只启动一次，健康后台不重启。默认runtime缺失时复用已验证环境/打包时生成的仅ASR路径提示，首次保存后持久化；有效及无效已有配置原字节保留，不下载模型、不复制密钥、不迁移数据。用户窗口/会话密钥不动，待获准换包后复现。针对性验证、源码SHA与包哈希见r4交付TXT；r3保留。

2026-10-12 断线续建完成：主树未写入，既有独立候选bbc4f97b3a0b8687b5a0cd285a356a25a6f5ae25已离线冻结并构建NSIS，应用版本0.1.4/候选v0.1.4-r3 Fluent02。安装器14,405,575字节，SHA256 a82eb51643fc50eb8a2c1a86bd6fff1631465be7a3f237f4d70f616ec75ae321。源码provenance与资源门禁、95载荷、前端dist、478许可文件、Tauri标准三字节bundle戳校验通过；旧安装器和原未跟踪交付未变。真实冻结后台用既有公开Nano结果验证启动、鉴权、审核v2、5文件字节/Range、HTML原始字节与shutdown退出0，没有新ASR/API。首轮HTML比较因CRLF规范化失败，验收脚本改原始字节后通过，产品未改。CUA浏览器策略两次失败，无新GUI截图，native不可用；没有自动安装/上传/推送。完整工件、手动本机打开脚本、TXT和验证JSON在独立SoundQuill_Integrated_20261011_v0.1.4-r3交付目录。此记录是构建后的文档补充，构建源码仍固定bbc4f97。

后续在既有独立工作树建立v0.1.4-r3整合候选，合入3091d4固定后端与10c6eb Fluent前端。生产主树合入被自动审批拒绝，主树保持3091d4，没有覆盖原未跟踪交付；不声称已更新生产。唯一README冲突保留双方内容，DeepSeek非秘密URL/模型只预填表单，key为空、无真实分析调用。构建及实际验证结果见独立交付TXT与docs/integrated-candidate-v0.1.4-r3.md；不覆盖旧候选/不自动安装/不上传。

9752dd审查三项修复位于providers、long_analysis及其回归；review角色正文/版本同步更新。未合并独立UI分支、未推送、未下载模型、未用真实凭据或API。原未跟踪deliverables/v0.1.3-r2/保留。本轮真实TCP仅是本机隔离合成网络回归，不是实际服务商验收。固定提交SHA和最终测试记录在本机TXT交接，后续需独立复审后再进行UI整合/真实服务/原生验收。
