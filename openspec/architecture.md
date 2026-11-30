<!-- Original HearAI OpenSpec supplied by user; Status: Draft. Project renamed SoundQuill（听见） on 2026-10-11. Original requirements remain below; blank lines normalized. Implementation decisions are separate in docs/decisions.md. -->

# HearAI Architecture

2026-10-22 连续阅读基础：[来源单元、统一会话与字符锚点](continuous-reader-foundation-20261022.md)。这是待布局审核的前端替换基础，尚未接入主页面；不改变旧存储、后端、安全或发送协议。

2026-10-16 增量契约：[文字服务就绪与分析设置保存反馈](text-service-readiness-20261016.md)。文字服务寿命与 ASR 配置就绪分离，保留既有凭据、所属实例与发送同意边界。

## v0.1.3 实现边界（原 Draft 技术栈保持）

v0.1.3-r1：官方externalBin相对路径NSIS候选已生成并完成资源/后台烟测；未进行真实安装或原生窗口验收。构建绑定实际提交c43d819与全载荷哈希；生成schema元数据单独记录，不改变架构。

ASR 外部 Python/模型与桌面 API Python 继续隔离。发布后端采用 PyInstaller onedir，Tauri externalBin 携带 sidecar，Rust 自有监督器保留 Child/Windows Job Object；不开放前端任意 shell。安装版数据与配置位于 LOCALAPPDATA/SoundQuill，安装目录只承载代码资源。截止后路径修正脚本未复验，完整安装包未验收。

摘要通过官方本地 Ollama /api/tags 与 /api/chat，固定回环地址、不使用代理，分块→合并；结构化引用必须指向真实转写分段，时间由源分段推导，结论需人工复核。与 ASR 共用串行锁，摘要工作进程可取消/超时；请求 keep_alive=0，但真实 Ollama 取消后卸载显存行为未测。无服务/模型时返回可读失败，不触发下载或远程服务。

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
ASR Provider 声明实际时间单位和来源。Nano 沿用已核验的本机 CTC 对齐。SenseVoice 在固定 20 秒 PCM 分片上使用 FunASR 原生 CTC 对齐，核对完整显示文本和原生词的对应关系，将毫秒转换为秒。仅允许在一帧误差内裁切到实际 PCM 结尾，或在 1 毫秒取整重叠处裁切到上一个原生区间末尾。区间须保持正长度和单调顺序。

SenseVoice 单个有文字的分片缺少可靠词级对齐时，保留文字和其他分片的词级时间。若整份资料仍有有效对齐，异常分片以原始 PCM 窗口作为单独一条字幕和回听范围，标为音频分片。全篇无可靠时间时仅导出文字和 JSON。有效字幕通过现有完成流程打开连续阅读和分析界面，全文按原生词区间回听。共享一个原生词区间的句子共用一个回听入口。

## v0.1.2 桌面后端生命周期

原技术栈保持。开发态Tauri setup用Rust标准受控进程启动已配置API Python，不向前端开放任意shell命令。
Windows Job Object先登记后端，随后经继承stdin启动握手允许运行；所属后代自动归组，应用崩溃/退出关闭Job时回收。
backend.desktop独占绑定127.0.0.1:8765，冲突明确失败；ASGI就绪及配置健康检查后通过所属stdout返回随机实例标识。
前端通过唯一backend_status命令核验所属进程仍活着、实例与API健康一致，之后才建立临时访问会话，不保存密钥。
关闭时发送shutdown，EOF也触发退出；最多等待20秒，再仅终止所属进程树。
正式sidecar拟采用官方PyInstaller onedir和Tauri externalBin；本轮只交付既有Python环境开发包，不嵌模型、不新建安装系统。
