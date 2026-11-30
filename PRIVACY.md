# Privacy · 隐私说明

**English** · [简体中文](#简体中文)

_Last updated: 2026-11-30_

SoundQuill is a desktop app you run on your own computer. **It has no accounts, no servers of its own, no telemetry, no analytics and no crash reporting.** The maintainers never receive your files, transcripts, settings or usage data.

## What stays on your computer

| Data | Where | Notes |
|---|---|---|
| Imported media, subtitles and text, transcripts, checkpoints, reading results | `%LOCALAPPDATA%\SoundQuill-R11\data\` | Kept until you delete them in the app or remove the folder. |
| Engine settings (Python path, model paths and revisions) | `%LOCALAPPDATA%\SoundQuill-R11\runtime.json` | Stores file paths only. Never stores credentials. |
| Analysis preferences (endpoint URL, model name, limits) | Inside the app data folder | **Your API key is not saved** (see below). |
| Startup diagnostics | `%LOCALAPPDATA%\SoundQuill-R11\startup-diagnostics\` | Local timing and error codes. Never uploaded. |
| UI cache | WebView2 user-data folder in your profile | Managed by Microsoft Edge WebView2. |
| Speech models | SoundQuill's download folder or an existing folder it reuses | Never uploaded. |

> The folder is still named `SoundQuill-R11` for compatibility with existing installs. Models downloaded by SoundQuill go to `%LOCALAPPDATA%\SoundQuill-R11\models\`. Models it reuses stay where they already are.

**Speech recognition runs entirely on your machine.** The speech worker loads models only from local folders. It sets `trust_remote_code=False`, disables model update checks, and replaces FunASR's runtime package installer with one that does nothing. The backend listens only on `127.0.0.1` and stops when you close the desktop window.

## When SoundQuill uses the network

SoundQuill connects to the internet in only two situations, and both require you to take action first:

1. **Downloading a speech model.** This happens only when no usable local model was found **and you clicked Download**. SoundQuill connects to the model host you pick (ModelScope or Hugging Face) and requests the model files. As with any download, that host sees your IP address and a standard HTTP request. SoundQuill sends no identifiers, account details or file contents.
2. **AI analysis and Q&A.** This is off until you turn it on. When enabled, SoundQuill sends the **text** of the document you are analysing (never audio or video), together with your prompt, to the **OpenAI-compatible HTTPS endpoint you entered**. The settings form suggests an example endpoint (DeepSeek), but nothing is sent until you save the settings **and** allow text upload. Your provider's own privacy policy and terms apply to that text.

SoundQuill only accepts HTTPS endpoints, rejects URLs that contain embedded credentials or query strings, and never retries failed paid requests automatically.

## Your API key

You type the key into the app. It is held **only in memory** for the current session and sent only in the `Authorization` header to the endpoint you set. It is never written to disk, logs or diagnostics, and it is gone when the app restarts. SoundQuill also checks analysis output and refuses to display text that echoes your key back.

## Your control

- Delete a document from the library, or remove its file from the data folder, to erase it and its results.
- Uninstalling preserves the shared SoundQuill library and model folders. **Delete the application data** clears this installation's WebView2 data.
- Leave AI analysis switched off and SoundQuill never sends your content anywhere.

## Children

SoundQuill is a general-purpose tool. It does not knowingly collect any personal information, from children or anyone else.

## Changes

Changes to this notice are tracked in this repository's commit history.

---

## 简体中文

_最后更新：2026-11-30_

听见是一款运行在你自己电脑上的桌面应用。**它没有账号，没有自己的服务器，也没有遥测、统计或崩溃上报。** 维护者不会收到你的任何文件、转写内容、设置或使用数据。

### 留在本机的数据

| 数据 | 位置 | 说明 |
|---|---|---|
| 导入的媒体、字幕和文本，转写结果，检查点，阅读结果 | `%LOCALAPPDATA%\SoundQuill-R11\data\` | 在应用中删除或手动删除该文件夹之前一直保留。 |
| 引擎设置（Python 路径、模型路径与版本） | `%LOCALAPPDATA%\SoundQuill-R11\runtime.json` | 只保存路径，从不保存凭据。 |
| 分析偏好（接口地址、模型名、额度） | 应用数据目录内 | **不保存 API 密钥**（见下文）。 |
| 启动诊断 | `%LOCALAPPDATA%\SoundQuill-R11\startup-diagnostics\` | 本地记录的耗时和错误代码，从不上传。 |
| 界面缓存 | 用户目录下的 WebView2 数据文件夹 | 由 Microsoft Edge WebView2 管理。 |
| 语音模型 | 听见的下载目录或复用的现有目录 | 从不上传。 |

> 为兼容已有安装，文件夹名仍为 `SoundQuill-R11`。听见下载的模型放在 `%LOCALAPPDATA%\SoundQuill-R11\models\`。复用的已有模型保持原位置。

**语音识别完全在本机完成。** 语音工作进程只从本地目录加载模型：设置 `trust_remote_code=False`，关闭模型更新检查，并把 FunASR 的运行时依赖安装器替换为不执行任何操作的版本。后端只监听 `127.0.0.1`，关闭桌面窗口时随之停止。

### 什么时候会联网

只有以下两种情况会联网，而且都必须由你先操作：

1. **下载语音模型。** 仅在找不到可用的本地模型、**且你点击了下载**时发生。听见会连接你选择的模型源（ModelScope 或 Hugging Face）并请求模型文件。和任何下载一样，对方能看到你的 IP 地址和一个普通的 HTTP 请求。听见不发送任何标识、账号信息或文件内容。
2. **AI 分析与问答。** 默认关闭。开启后，听见会把待分析文档的**文字**（从不发送音视频）连同你的提问，发送到**你填写的 OpenAI 兼容 HTTPS 接口**。设置页会预填一个示例接口（DeepSeek），但在你保存设置**并**允许发送文字之前，不会发送任何内容。这些文字适用该服务商自己的隐私政策和条款。

听见只接受 HTTPS 接口，拒绝带内嵌凭据或查询参数的地址；付费请求失败时不会自动重试。

### 你的 API 密钥

密钥由你在应用内输入，**只保存在本次会话的内存中**，并且只通过 `Authorization` 请求头发给你设置的接口。它不会写入磁盘、日志或诊断，应用重启后即被清除。听见还会检查分析输出，拒绝显示回显了密钥的内容。

### 你可以掌控的

- 在文档库中删除文档，或删除数据目录中对应的文件，即可清除该文档及其结果。
- 卸载时会保留共用的文档库和模型目录。勾选**删除应用程序数据**会清除本安装版本的 WebView2 数据。
- 只要不开启 AI 分析，听见就不会把你的内容发送到任何地方。
