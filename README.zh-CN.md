<div align="center">

<img src="src/assets/brand/soundquill-mark.svg" width="88" height="88" alt="听见 Logo">

# 听见 · SoundQuill

**把几个小时的音视频，变成真正读得下去的内容 —— 全程在你自己的电脑上。**

本机语音识别 · 分层阅读 · 每个结论都能回到原话的那一秒。

[English](README.md) · **简体中文**

[![Release](https://img.shields.io/github/v/release/chemzi/soundquill?display_name=tag&sort=semver)](https://github.com/chemzi/soundquill/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-2563eb.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-0f172a)
![Local-first](https://img.shields.io/badge/%E8%BD%AC%E5%86%99-100%25%20%E6%9C%AC%E6%9C%BA-16a34a)
[![Tauri 2](https://img.shields.io/badge/Tauri-2-24c8db?logo=tauri&logoColor=white)](https://tauri.app)
[![FunASR](https://img.shields.io/badge/ASR-FunASR%20·%20SenseVoice-f97316)](https://github.com/modelscope/FunASR)

<a href="https://github.com/chemzi/soundquill/releases"><b>下载 Windows 版</b></a> ·
<a href="#-快速开始">快速开始</a> ·
<a href="#-隐私设计">隐私</a> ·
<a href="#-从源码构建">从源码构建</a>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/home-dark.png">
  <img src="docs/assets/home-light.png" width="860" alt="听见首页：拖入音视频、字幕或文本即可开始阅读">
</picture>

</div>

---

## 为什么做听见

你录了一场两小时的访谈，存了一节课、一期播客、一次很长的会议。你*知道*要找的那句话就在里面 —— 可重听一遍要两小时，一整面没有分段的转写稿也好不到哪去。

听见就是为这一刻做的。把文件拖进来，它会：

1. **用你自己的显卡完成转写**（FunASR 模型），音频不离开你的电脑。
2. **把内容排成一本可以略读的书**：精简、全文、关键句、要点、导图。
3. **让每个结论都经得起核对。** 每条要点、每个导图节点、每个回答都带着 `1:52–2:14` 这样的时间胶囊，点一下就回到原句，还能直接回听。

它不是一份"你只能选择相信"的摘要，而是一个让你*随时核对*的阅读器。

## ✨ 功能一览

| | |
|---|---|
| 🎙️ **本机离线转写** | SenseVoiceSmall（默认，速度快）或 Fun-ASR-Nano（中文更强、时间戳更细），通过 FunASR + CUDA 在本机运行。 |
| 📖 **五种读法** | 精简 · 全文 · 关键句 · 要点 · 导图，同一份文档一键切换。 |
| 🔗 **处处可溯源** | 要点、导图节点和问答回答都带时间引用，直接链接回原始音频。 |
| 🗺️ **两种导图布局** | 横向层级树或卡片流，支持全部展开/收起和"返回原阅读位置"。 |
| 💬 **针对文档提问** | 问答抽屉只依据当前文件作答并附引用；依据有限时会明确说明。 |
| 📥 **有什么就用什么** | MP3、WAV、MP4、MKV、MOV、SRT、VTT、TXT、MD，也可以直接粘贴转写稿。 |
| ⏯️ **长任务可续跑** | 转写带检查点，取消或重启后可以继续；已完成的结果不会重复处理。 |
| 🌗 **浅色/深色 · 中文/English** | 在侧边栏一键切换。 |

## 📸 快速一览

### 手头有什么，就从什么开始

拖入音视频、字幕或文本，或者直接粘贴转写稿。打开过的文件都会留在左侧文档库，随时秒开。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/home-dark.png">
  <img src="docs/assets/home-light.png" width="820" alt="首页：左侧文档库，右侧拖放区，支持 MP3、WAV、MP4、MKV、MOV、SRT、VTT、TXT、MD">
</picture>

<sub>截图跟随 GitHub 主题切换 —— 切到深色模式即可看到深色界面。</sub>

### 能核对的要点

每条要点都标出它来自哪些时间段。`+1` 表示还有更多依据段落，点 **原文** 直接跳进转写全文。

<img src="docs/assets/reader-points.png" width="820" alt="要点视图：编号要点，每条带时间引用胶囊和原文链接">

### 看见结构，而不只是文字

导图把一段很长的录音变成可以导航的大纲。悬停节点时，窗口底部会预览对应原句及其时间。

<img src="docs/assets/reader-map-tree.png" width="820" alt="层级树布局的导图，底部显示原句预览和时间戳">

### 提问，并拿到出处

在全文旁打开问答抽屉，就*这份*文档随便问。回答只依据原文，同样带可点击的时间引用。

<img src="docs/assets/qa-drawer.png" width="820" alt="全文旁打开问答抽屉，显示带时间引用的回答">

<sub>所有截图均使用为测试准备的合成示例内容。</sub>

## 🔒 隐私设计

听见是"本地优先"，不是"差不多本地"。

- **转写永远不出本机。** 语音工作进程只从本地目录加载模型（`trust_remote_code=False`，关闭更新检查），并主动拦截 FunASR 的运行时依赖安装。
- **应用只和自己通信。** 后端只监听 `127.0.0.1`，由桌面窗口独占管理，窗口关闭即随之退出。
- **AI 分析需主动开启，并由你掌控。** 精简、要点、导图和问答使用*你自己选择*的 OpenAI 兼容 HTTPS 接口。在你完成配置并明确允许发送文字之前，不会发送任何内容。
- **API 密钥从不写入磁盘。** 仅在本次会话的内存中保存，重启即清除；已保存的结果不受影响。
- **数据留在你的用户目录** `%LOCALAPPDATA%` 下。无账号、无遥测、无统计。
- **是否下载模型由你决定。** 找不到本地模型时，听见会先征得同意再下载，逐个文件校验 SHA-256，并优先复用你已有的模型。

详见 [PRIVACY.md](PRIVACY.md) · 安全问题报告：[SECURITY.md](SECURITY.md)

## 🚀 快速开始

### 运行要求

| | 最低要求 |
|---|---|
| 系统 | Windows 10（21H2 及以上）或 Windows 11，x64 |
| 显卡 | 支持 CUDA 的 NVIDIA 显卡 —— SenseVoiceSmall 约需 1.6 GB 空闲显存，Fun-ASR-Nano 约需 2.2 GB |
| 媒体工具 | [FFmpeg](https://ffmpeg.org/download.html)（`ffmpeg` 与 `ffprobe` 在 `PATH` 中） |
| 语音运行环境 | 安装了 CUDA 版 PyTorch 和 [FunASR](https://github.com/modelscope/FunASR) 的 Python 环境 |
| 可选 | 用于分析和问答的 OpenAI 兼容 HTTPS 接口 |

> 没有显卡？仍然可以导入字幕（SRT/VTT）或文本，使用全部阅读视图。

### 安装

1. 从 [**Releases**](https://github.com/chemzi/soundquill/releases) 下载 `SoundQuill_<版本>_x64-setup.exe` 并运行。安装包很小：**不**内置模型、PyTorch 或 FFmpeg。
2. 首次启动时，听见会查找你已有的语音模型（旧版听见安装、`.local-runtime.json`、ModelScope / Hugging Face 缓存），找到即**直接复用，不重复下载**。
3. 打开**设置 → 语音模型**，可下载默认的 **SenseVoiceSmall** 或可选的 **Fun-ASR-Nano**。下载需要你确认，中断后可续传，每个文件都做 SHA-256 校验。
4. 如果面板仍提示未找到语音运行环境，用文本编辑器打开 `%LOCALAPPDATA%\SoundQuill-R11\runtime.json`，添加 `"asr_python": "D:/speech-venv/Scripts/python.exe"`，路径改成你安装了 CUDA 版 PyTorch 和 FunASR 的 Python。保留文件里已有的模型字段，再点**重新检测本地模型**。
5. 拖入文件即可开始阅读。要启用分析和问答，打开**设置 → AI**，填写接口地址、模型和密钥，并允许发送文字。

## 🛠️ 从源码构建

```powershell
git clone https://github.com/chemzi/soundquill.git
cd soundquill
npm ci
py -3.10 -m venv .venv; .\.venv\Scripts\pip install -r requirements-api.lock

# 告诉听见你的 Python 和本地模型在哪里
Copy-Item .local-runtime.example.json .local-runtime.json   # 然后修改其中路径

npm run build
.\scripts\start.ps1           # 浏览器模式：http://127.0.0.1:8765
```

Windows 安装包：先用 `packaging/build-freeze.ps1` 通过 PyInstaller 冻结后端，再用 `packaging/build-installer.ps1` 经 Tauri 生成 NSIS 安装包。完整流程和测试见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 🧱 工作原理

```text
┌──────────────── Tauri 2 桌面外壳（Rust）──────────────────────┐
│  React 19 界面 · 阅读器 · 导图 · 问答抽屉                     │
└───────────────┬──────────────────────────────────────────────┘
                │ http://127.0.0.1（独占，仅本机回环）
┌───────────────▼──────────────────────────────────────────────┐
│  FastAPI 后端（冻结的 Python 附属进程）                       │
│  导入 · 媒体检查（FFmpeg）· 任务与检查点 · 阅读数据           │
└───────┬───────────────────────────────────────┬──────────────┘
        │ 可随时终止的工作进程                  │ 需开启 · HTTPS · 你的密钥
┌───────▼────────────────────────┐   ┌──────────▼──────────────┐
│ FunASR（CUDA）                 │   │ OpenAI 兼容接口         │
│ SenseVoiceSmall / Fun-ASR-Nano │   │ （仅用于分析与问答）    │
└────────────────────────────────┘   └─────────────────────────┘
```

## ❓ 常见问题

- **听见可以完全离线使用吗？** 可以。本机音视频转写（FunASR + CUDA 运行 SenseVoiceSmall / Fun-ASR-Nano）、字幕导出（`SRT`、`VTT`、`TXT`、`JSON`）和原音回听全程 100% 离线，无需注册账号；AI 精读与问答默认关闭，仅在你主动配置接口后启用。
- **SenseVoiceSmall 和 Fun-ASR-Nano 怎么选？和 Whisper 工具相比有什么区别？** 默认的 SenseVoiceSmall 速度极快（约 1.6 GB 显存，RTX 3070 Ti 实测超 20 倍实时并带原生词级时间戳）；Fun-ASR-Nano（约 2.2 GB 显存）适合对中文长录音切分精度要求更高的场景。相比只输出纯文本的命令行转写工具，听见直接把转写稿变成五种分层阅读视图和可溯源的思维导图/问答。
- **没有 NVIDIA 显卡也能用吗？** 可以。直接拖入现成的 `SRT`、`VTT`、`TXT`、`MD` 文件或粘贴转写稿，在任意 Windows 10/11 电脑上都能使用精简、要点、导图和带引用的问答。
- **支持哪些语言和导出格式？** 界面支持简体中文与 English 一键切换；输入支持 `MP3`、`WAV`、`MP4`、`MKV`、`MOV`、`SRT`、`VTT`、`TXT`、`MD`，转写结果支持导出 `SRT`、`VTT`、`TXT` 和 `JSON`。

## 🤝 参与贡献

欢迎提交问题、想法和 Pull Request，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。在 Issue 和测试中请只使用公开或合成的媒体，切勿附上私人录音或 API 密钥。

## 📜 许可证

听见以 [MIT 许可证](LICENSE) 发布。

语音模型、PyTorch、FunASR 和 FFmpeg **不随安装包分发**，各自遵循其许可证；详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。图标来自 [Fluent UI System Icons](https://github.com/microsoft/fluentui-system-icons)（MIT）。

## 🙏 致谢

特别感谢 [TextFold](https://github.com/chenxiachan/textfold) 提供的分层阅读与锚点溯源设计思路（本项目面向音视频转写稿做了独立实现）。

[FunASR](https://github.com/modelscope/FunASR) 以及 [SenseVoice](https://github.com/FunAudioLLM/SenseVoice) / [Fun-ASR](https://github.com/FunAudioLLM/Fun-ASR) 团队 · [Tauri](https://tauri.app) · [React](https://react.dev) · [FastAPI](https://fastapi.tiangolo.com) · [FFmpeg](https://ffmpeg.org)。

<div align="center"><sub>如果听见帮你省下了一个下午的重听时间，点个 ⭐ 能让更多人找到它。</sub></div>
