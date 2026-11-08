# 导图视觉可读性 · 2026-11-08

## 授权与范围
用户要求改进听见导图：不直观、不清晰、要点拥挤、主题视觉难区分。本变更只改导图展示，不改来源、模型生成、引用、储存或业务接口。关键句是独立功能，由另一变更负责。

## 实现
- 原横向密排改为明确主题边界：主题编号、6色循环主题边线、主题标题、来源时间和要点总数。编号和空间分组不依赖颜色识别。
- 层级导图保留主题到要点的纵向连线；主题卡片支持两栏比较，900px以下单栏。
- 全部要点和完整标题保留，不截断；长句换行、行距1.8，节点间距12px，独立原句按钮。
- 保留展开/折叠全部、单主题折叠、原句核对、定位来源和返回路径。移动端不压缩字体或靠横向滚动展示。
- 导图CSS独立，使用实际构建入口导入；无新增依赖。

## 本次验证
- Node定向13项通过：导图展示约束、阅读投影、布局、重排。属于工程检查，不是用户审美验收。
- 实际Vite构建99模块通过，输出仅隔离目录，未替换1420部署。
- 官方Chrome、实际构建、纯合成3主题36条长要点：层级/主题卡片切换、全收起/展开、原句弹层、定位来源高亮通过。
- 390px iframe响应式检查：正文可用宽373px，scrollWidth373px，按钮横向溢出0。未声称真手机验收。
- 首次发现旧卡片规则隐藏要点编号，补显式display:block，重构建并复验通过。保留这一发现，不把初版当最终版证据。
- 同一构建附带关键句功能的合成可见性检查通过，语义质量不在此导图验证范围。

## 限制与后续
尚未替换用户正在使用的1420服务，也未在真实资料上验证新样式或取得用户审美确认。源数据、已保存结果、API会话、用户未保存设置和原故障标签未动。无模型调用、凭据读取、推送或发布。
隔离验收使用tests/reader-mindmap-browser-fixture.mjs，本机1543，20分钟自动停止；仅展示合成数据并拒绝非GET请求。

## 集成复查 · 2026-11-08
产品候选固定提交 f34f95697fc8db8f8fc40e4d6a192f7f1e3e1211，13文件，不包含独立summary v4候选。基线1d470ea02f16c396de394e8fcbe6f62d4563d6ac保留；运行目录仍为原dcaeb28，未部署/重启，生产回滚路径没有变化。

HTTP合成集成复查先以已有Python解释器复现开篇等待超时，诊断发现请求计数0、preparation阶段失败。静态定位为测试替身SyntheticAnalysis仍实现旧provider_factory，而当前workflow要求build_provider；本批未改变该生产调用。仅改夹具接口后，正常开篇、全文及纠错接受/撤销走通，但取消用例暴露竞态：running状态先于实际generate_stream调用，旧断言强求第4次调用不成立。

经新增证据支持的有界复验授权，测试明确区分发送前取消（999字尚未准入，随后达到1000字及完成仍不发送）与在途取消（先确认合成provider已进入再取消）。实际9/9通过；未修改生产调度。诊断输出仅用于合成夹具，不读取真实凭据/资料。所有失败日志保留，不将先前失败改写成通过。

运行命令：SOUNDQUILL_TEST_PYTHON设为已有Python解释器；node --test tests/workflow-integration.test.mjs。此命令只验证本机合成HTTP集成，不是生产验收或实际模型语义质量结论。

## 2026-11-08 deployment cache identity
Actual deployed browser retained old reader HTML despite new served HTML and build identity. The host now versions the iframe URL by the validated health build commit; no source IDs, analysis requests, credentials or scheduler changes. Targeted first run: 16/25 passed, 9 host harness cases failed because its stripped-import dependency map lacked the new pure helper. Added that actual helper to the harness and retained all assertions for one bounded rerun. Deployment build must preserve VITE_SOUNDQUILL_DEV_PORT=1420 and VITE_SOUNDQUILL_ASR_TRIAL=1.
