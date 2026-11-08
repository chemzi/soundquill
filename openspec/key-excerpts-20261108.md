# 关键句：独立原话阅读改进（2026-11-08）

## 用户目标与边界
用户明确导图与关键句是两件事。关键句的目标是帮助回看、引用真正值得保留的原话，而不是复述导图要点或生成另一篇摘要。不得把来源匹配视为语义有效。

## 发现
`backend/reader_contract.py` 的 excerptSentenceIds 原先只有真实ID要求，没有具体信息、指代完整、条件/否定保留标准。`reading-projection.js` 按模型ID顺序投影；reader-runtime 逐句堆叠，非连续句没有断开提示，读者难以补齐语境。

## 当前修改
- 仅 bundle 增加独立关键原话编辑标准：具体结论/定义/决定/要求/证据，必要上下文、限定及归属完整，宁缺毋滥，不复制要点引用集合。
- 关键句投影按来源位置排序，按连续句划分片段，不更改保存结果或原文。
- 每片段可展开前后各一句，标明这些是上下文而非选中句；可定位原句/使用已有原段时码回听。相邻一句不是语义完整性保证，完整语境仍通过定位来源读取。
- 旧结果只改善阅读，不冒称重新挑选。新提示只对之后获授权生成生效，不自动重跑、不迁移旧结果。
- 独立 CSS，和导图视觉实现互不依赖。无新依赖、付费调用、发布、服务重启。

## 验证与停止预算
首轮及最多一次有依据修正。第一次写脚本因 here-string 语法未执行，检查后一次修正成功；系统 Python 缺 pytest，改用启动脚本已知现有环境一次通过。JS 11/11（新关键片段3项加既有引用/契约8项）；Python 9/9（新提示1项加既有阅读契约8项）。覆盖来源排序/连续边界、上下文、空结果、ID错误、Unicode原文核对、HTML转义及真实定位，不证明模型语义质量。

## 后续验收
同一隔离合成构建由导图负责人检查关键句可见、上下文展开、定位行为。实际模型质量须用获授权样本与调用预算独立检查：具体信息价值、指代可解、限制不丢、不拼接误导、引用可追溯。当前不能声称产品已部署或真实语义已达标。

## 2026-11-08 subtitle context follow-up (offline candidate, not deployed)

Actual deployed display exposed a pasted WEBVTT document whose standalone timing rows were treated as source sentences. Context used the immediately adjacent sentence index, so the context panel showed timing metadata rather than neighboring prose. This patch skips only complete WEBVTT header/timing rows during context navigation. It preserves the source text, every sentence ID/range, selected excerpt groups and source highlighting. It does not merge quotes across metadata or claim to improve historical selection quality.

Two bounded offline test batches: before fix the new context case failed (expected preceding prose s2, actual timing row s3); after fix, key-subtitle-context + key-excerpts + reader-production passed 10/10. Synthetic source-focus checks with emoji offsets and a conflicting claim highlight passed, but do not resolve the observed browser target/highlight mismatch. That observation remains uncertain and requires a stable, exact DOM-target browser check; no speculative mapping change was made. No model calls, data edits, production build, restart or deployment. Historical fragmentary selection remains a separate unaccepted quality issue.
