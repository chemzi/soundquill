<!-- Original HearAI OpenSpec supplied by user; Status: Draft. Project renamed SoundQuill（听见） on 2026-10-11. Original requirements remain below; blank lines normalized. Implementation decisions are separate in docs/decisions.md. -->

# HearAI Product Specification

Version:
0.1.0

Status:
Draft

# 1. 项目名称

HearAI

中文名：
听见 AI

# 2. 产品定位

HearAI 是一个运行于个人 Windows 工作站的本地 AI 视频理解助手。

目标：

将用户的视频、音频内容转换为：

- 高准确率文字
- 时间轴字幕
- 结构化摘要
- 可检索知识资产

核心理念：

视频不是观看一次的消耗品，而应该成为可以被 AI 理解和复用的信息资产。

# 3. 用户场景

## 场景1：课程学习

用户下载：

- 课程视频
- B站教学视频
- 学术讲座

HearAI 自动生成：

- 完整字幕
- 章节划分
- 知识总结
- 复习问题

## 场景2：会议整理

输入：

会议录像

输出：

- 发言整理
- 决策事项
- 待办任务

## 场景3：内容研究

输入：

访谈、纪录片、论文报告

输出：

- 核心观点
- 时间索引
- 引用片段

# 4. 产品原则

## Principle 1

Local First

默认所有数据本地处理。

禁止：

- 默认上传用户视频
- 云端依赖

## Principle 2

Quality First

优先保证：

中文识别准确率

而不是最低资源消耗。

## Principle 3

Beautiful by Default

UI必须达到：

消费级产品标准。

禁止：

- 黑框程序
- 工具感UI
- 工程调试界面作为主体验

## Principle 4

AI Native

AI不是附加按钮。

整个流程围绕：

理解内容

设计。

# 5. MVP目标

版本：

v0.1

必须实现：

## 输入

支持：

- mp4
- mkv
- mov
- mp3
- wav

## 处理

自动：

视频解析

↓

音频提取

↓

ASR

↓

字幕生成

↓

摘要生成

## 输出

生成：

- txt
- markdown
- srt
- json

# 6. 非目标

v0.1不做：

- 云端同步
- 多用户
- 手机端
- 视频编辑

# 7. 长期方向

HearAI = Personal NotebookLM

未来支持：

- 视频知识库
- 跨视频搜索
- 视频问答
- 自动学习卡片
- 思维导图生成
