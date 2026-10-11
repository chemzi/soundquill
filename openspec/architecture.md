<!-- Original HearAI OpenSpec supplied by user; Status: Draft. Project renamed SoundQuill（听见） on 2026-10-11. Original requirements remain below; blank lines normalized. Implementation decisions are separate in docs/decisions.md. -->

# HearAI Architecture

# 1. 总体架构

                HearAI

                   UI

                   |

              Application API

                   |

        ----------------------

        |                    |

   Media Pipeline       AI Pipeline

        |                    |

      ffmpeg              LLM

        |

      ASR Engine

        |

   Transcript Store

# 2. 技术栈

## Desktop

Framework:

Tauri

Frontend:

React

TailwindCSS

## Backend

Python

FastAPI

## AI Runtime

PyTorch

CUDA

# 3. ASR模块

支持多模型：

ASR Provider Interface

接口：

transcribe(audio)

返回：

Transcript

结构：

{
text,
segments,
timestamps,
confidence
}

实现：

## FunASR

默认中文模型

## SenseVoice

快速模式

## Whisper

兼容模式

# 4. Media Pipeline

职责：

处理输入媒体。

功能：

- 文件检测
- 音频抽取
- 格式转换
- 长音频切片

工具：

ffmpeg

# 5. Transcript Storage

保存：

项目级目录

示例：

project/

video.mp4

audio.wav

transcript.json

subtitle.srt

summary.md

# 6. LLM Pipeline

输入：

Transcript

流程：

Chunking

↓

Local Summary

↓

Global Summary

↓

Final Report

# 7. Local LLM

优先：

Qwen系列

支持：

Ollama

# 8. Database

v0.1:

SQLite

未来：

Vector Database

# 9. Security

默认：

所有文件本地。

禁止：

未经用户确认上传。
