<!-- Original HearAI OpenSpec supplied by user; Status: Draft. Project renamed SoundQuill（听见） on 2026-10-11. Original requirements remain below; blank lines normalized. Implementation decisions are separate in docs/decisions.md. -->

# HearAI Requirements

# Functional Requirements

## FR-001 视频导入

系统必须支持：

拖拽导入视频文件。

支持格式：

mp4
mkv
mov

优先级：

P0

## FR-002 自动音频处理

系统必须自动：

检测音轨

提取音频

转换格式

## FR-003 ASR转写

系统必须支持：

本地语音识别。

要求：

中文优先。

输出：

文本+时间戳。

## FR-004 字幕生成

系统生成：

SRT字幕。

## FR-005 AI摘要

系统能够：

基于转写内容生成：

- 简短总结
- 详细总结
- 章节结构

## FR-006 项目管理

用户可以查看：

历史项目。

# UI Requirements

## UI-001

首次打开：

用户无需阅读说明即可理解。

## UI-002

支持：

拖拽操作。

## UI-003

显示：

处理进度。

## UI-004

支持：

视频播放和字幕同步。

# Performance Requirements

## PR-001

30分钟1080p视频：

普通模式：

10分钟内完成。

## PR-002

显存：

支持8GB GPU。

## PR-003

长视频：

不中断。

# Maintainability

## MR-001

模块化设计。

ASR

Media

LLM

UI

互相隔离。

## MR-002

所有关键设计写入docs。
