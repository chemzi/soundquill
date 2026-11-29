# 听见：短交接

2026-11-29：独立 Windows 安装候选升级为 1.3.3，安装身份为 SoundQuill R11 Candidate。工作台、设置和阅读器支持明暗配色及中英实时切换。参见 [1.3.3 界面契约](openspec/ui-redesign-133-20261129.md)、[分层阅读 v2](openspec/reader-pipeline-v2-20261129.md) 和 [输入限额](openspec/input-budget-upgrade-20261115.md)。验证范围为隔离的合成材料和独立构建。下方记录对应历史 Web 部署。

当前版本/入口以 [README.md](README.md) 为唯一导航。2026-11-02 按用户授权启用已完成的加载诊断版；没有追加产品实现或模型请求。

## 恢复上下文

- 当前运行实现提交为 `dcaeb28903723a6c6d2f4490dac0004b47fe58e9`；本次 Git 同步单独提交短入口、工作约定和原文归档，不改运行实现。当前源码分支见 Git，文档提交不代表重新部署。
- 私有 GitHub 仓库为 `https://github.com/chemzi/soundquill`；保留 `origin` 本地 bundle 基线，用独立 `github-private` remote 同步开发分支。同步前检查完整新增历史及敏感文件，推送后核对远端 SHA；不强推、不修改主分支。运行包、证据和备份仅本机保存。
- 实际运行：`../run-1420-dcaeb28-20261102/`，本机1420；[启用记录](../evidence/deployment-diagnostics-dcaeb28-20261102/启用与有限Chrome验收.txt)、[最终回执](../evidence/deployment-diagnostics-dcaeb28-20261102/final-handoff.json)。正常权限停止旧实例曾被拒，官方单次 require_escalated 执行后成功；不因此假设未来默认上下文可停止服务。不要以旧 PID 判断实例。
- 新一致备份为 [before-diagnostics-dcaeb28-20261102T053508Z](../rollback/before-diagnostics-dcaeb28-20261102T053508Z/)，旧 a798 运行包完整保留；回退沿用当前数据，不自动恢复快照。
- 冻结候选及 [包核验](../delivery-frame-a798cd4/verification.json) 保留原文，其中 `notDeployed` 是启用前快照；后续启用证据优先解释运行状态。不要重写历史包来追填状态。
- 当前及旧b3运行目录、原数据均保留；[切换前备份](../rollback/before-frame-a798cd4-20261030T113351Z/) 是历史回退材料，不可自动覆盖后来结果。回退须另核任务空闲/进程身份/授权，沿用当前数据；只用所属目录脚本，不动8765/8766。

## 按问题选择证据

| 问题 | 只读相关入口 |
| --- | --- |
| 框架加载/就绪/本地恢复 | [契约](openspec/reader-frame-loading-20261030.md)、[原空白诊断](../evidence/chrome-blank-diagnosis-20261030/Chrome阅读空白_只读诊断.txt) |
| 读取副作用/错误与请求退出 | [IO契约](openspec/reader-io-diagnostics-20261030.md) |
| 并发/统一阅读UI/压缩与引用目标 | [契约及有限验收](openspec/reader-concurrency-and-unified-ui-20261026.md) |
| 历史真实长文成本和质量 | [独立评估](../evidence/longform-review/quality-assessment.json)：2篇/25 HTTP/309175 tokens，结构完成不等于质量通过 |
| 自动准入/预算/文字发送 | [默认值与授权契约](openspec/reader-defaults-20261026.md) |
| 更早版本/原始完整说明 | [历史索引](docs/history/2026-11-01/INDEX.md)：先检索主题，仅取相关段落 |

工程检查与真实验收按版本区分：dcaeb28 有23项定向Node、97模块Web构建和本次有限真实Chrome阅读检查；旧版检查不相加。本版没有自然超时，诊断details/恢复未验；a798曾自然超时且一次恢复成功，不冒充本版证据。原空白根因、在线质量/速度/取消、完整回听及复杂锚点仍缺。没有新增模型请求来补齐这些缺口。

后续仅隔离合成场景补验：页面加载与初始化握手两类超时、收拢记录的键盘展开/收起、错误保留原尝试和一次恢复后的可见正文通过。见[同一契约中的验证记录](openspec/reader-frame-loading-20261030.md#2026-11-02-isolated-browser-verification)与 `tests/reader-frame-browser-fixture.mjs`；两fixture均已停止，测试标签关闭被工具拒绝且未重试。此前23项未重跑，运行1420未动；真实自然故障原因及生产资料本版恢复仍未验。

保留约束：私有截图/转写仅本机，不上传；不读/复制旧key，不放宽目的地/来源/授权代际及引用校验，不自动重试分析。若以后再次空白，应先在授权范围保存网络状态与 load/init/ready 时间线，再做有界诊断；本轮不执行该工作。

以后按 [AGENTS.md](AGENTS.md) 的短路由工作；审查人数仍遵循现行全局规则/技能及特殊门槛。全局单审路由已于2026-11-01获授权修改并验证，本文件不另行覆盖审查人数。所选 OpenSpec 仍是契约和进度来源；这份交接不创建任务或产品授权。
