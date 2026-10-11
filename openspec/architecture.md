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

## v0.1.1 实现补充（2026-10-11，原 Draft 架构保持）

FastAPI 仅绑定 127.0.0.1。TrustedHost 只接受 localhost/127.0.0.1，保留明确 Origin 白名单。
每次启动生成内存中的随机临时凭证；前端以明确 Origin 和自定义 bootstrap 请求头建立会话。
历史、转写、导入、取消、媒体与导出都要求凭证；HTML 媒体/字幕轨道仅在精确 GET 文件路由接受单个查询凭证。
导出以凭证请求头读取后生成本地 Blob 下载。禁止重复/冲突凭证，访问日志关闭，凭证不写入配置、SQLite、导出文件或浏览器持久存储。
此机制针对浏览器来源边界，不代表隔离同一用户恶意程序、XSS 或已被攻陷的白名单页面。桌面 WebView 兼容性须另行实测。
ffprobe/ffmpeg/ASR 均为受控、可超时、可取消的子进程，停止后等待退出。
ASR Provider 声明实际时间单位/来源；Nano 本机 CTC 对齐与 SenseVoice 文字退化分开记录。
时间戳校验真实 PCM 分片长度和跨输出/分片全局顺序，异常停止导出，不通过裁切或重新排序修补。
