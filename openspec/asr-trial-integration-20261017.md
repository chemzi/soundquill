# 独立ASR试用程序：默认关闭、显式worker接线

以52205db分析修复为基线，选择性合入aa59→f48f50f累积ASR源码、CPU测试与契约。abf5cdb只补结果文档。已有独立四窗审查仅支持opt-in继续评估，不批准默认/生产、通用准确率或提速；不移植另行实验runner，不再消耗已用尽的真实识别预算。

默认构建保持8765、原profile、原worker参数。专门的Cargo asr-trial feature在桌面初始化WebView之前将LOCALAPPDATA/WebView资料固定到独立试用家族，直接EXE与CMD均适用；native只启动同目录sidecar并传--port8766与试用标记，ready仅接受对应固定loopback URL。前端试用构建flag选择8766，trial Tauri配置的CSP只连8766，试用backend Origin允许8766而不放宽为任意URL。所有实例/Origin/capability/owned Job门禁保留；8766占用仍失败，不能接入旧8765或终止旧进程。

新任务checkbox默认false，新文件/新任务恢复false；仅Nano允许显式pause-safe-v1，选择SenseVoice撤销。POST缺字段仍fixed20且不新增历史job字段/CLI；开启时job保存input_boundary_policy，worker命令加显式CLI。resume不采纳新UI设置，沿用保存的job模式。后端拒绝未知模式及非Nano实验。worker/settings/真实帧plan进入checkpoint身份，不能跨模式复用。无ambient env自动启用。

实验最多6秒回看低能量范围，原20秒cap/300msquiet/150ms两侧裕量/local960格/真实尾帧不变；无quiet仍标unsafe硬切。原文字、重复词、数字与引擎观测时间不改写。实验incremental读取器明确拒绝假装固定网格，暂等待最终全文，因此没有运行中稳定原文或1000字开篇初判；UI须提前说明。默认fixed20原增量路径保留。冻结包必须带实际裸worker和helper，校验相应文件SHA并实际从workers路径导入CPU验证。

独立试用资料首次无引擎时提供三个用户输入路径（ASR Python/Nano model/Nano code），仅本试用版端点接受，拒绝额外字段、相对路径和不存在路径；用exclusive create，已有runtime配置不覆盖。不读取或搬运旧用户配置、API密钥或媒体，不自动下载依赖/模型。保存路径不是执行识别或质量通过；现有模型完整性、CUDA/显存及进程退出门禁仍由原流水线核查。

验收包括：实际create/resume API与process_job命令捕获、默认关闭反证、CPU mock worker两种分支/检查点/时间与文本、trial首配不覆盖、双构建端口/Origin/CSP一致、冻结资源来源、真正启动自有Tauri/WebView窗口并操作实验复选框/文字导入。合成/CPU/HTTP不替代原生UI或真实模型质量。只有自有新窗口/后端可关闭；旧版本与用户配置保持原样。截图仅内部QA，不上传私人画面。交付必须是完整便携程序包（同目录EXE+sidecar+_internal），附精确双击入口和简短步骤，私有Drive下载回读一致。

独立挑刺返修：实验任务运行中，原文/自动阶段/开篇卡片持续显示等待最终全文与无开篇初判，不再展示1000字触发承诺；默认fixed20提示保留。
