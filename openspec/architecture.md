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

## v0.1.2 桌面后端生命周期

原技术栈保持。开发态Tauri setup用Rust标准受控进程启动已配置API Python，不向前端开放任意shell命令。
Windows Job Object先登记后端，随后经继承stdin启动握手允许运行；所属后代自动归组，应用崩溃/退出关闭Job时回收。
backend.desktop独占绑定127.0.0.1:8765，冲突明确失败；ASGI就绪及配置健康检查后通过所属stdout返回随机实例标识。
前端通过唯一backend_status命令核验所属进程仍活着、实例与API健康一致，之后才建立临时访问会话，不保存密钥。
关闭时发送shutdown，EOF也触发退出；最多等待20秒，再仅终止所属进程树。
正式sidecar拟采用官方PyInstaller onedir和Tauri externalBin；本轮只交付既有Python环境开发包，不嵌模型、不新建安装系统。
