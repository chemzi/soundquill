<div align="center">

<img src="src/assets/brand/soundquill-mark.svg" width="88" height="88" alt="SoundQuill logo">

# SoundQuill · 听见

**Turn hours of audio and video into something you can actually read — on your own machine.**

Local speech recognition, a layered reader, and answers that cite the exact second they came from.

**English** · [简体中文](README.zh-CN.md)

[![Release](https://img.shields.io/github/v/release/chemzi/soundquill?display_name=tag&sort=semver)](https://github.com/chemzi/soundquill/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-2563eb.svg)](LICENSE)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-0f172a)
![Local-first](https://img.shields.io/badge/transcription-100%25%20local-16a34a)
[![Tauri 2](https://img.shields.io/badge/Tauri-2-24c8db?logo=tauri&logoColor=white)](https://tauri.app)
[![FunASR](https://img.shields.io/badge/ASR-FunASR%20·%20SenseVoice-f97316)](https://github.com/modelscope/FunASR)

<a href="https://github.com/chemzi/soundquill/releases"><b>Download for Windows</b></a> ·
<a href="#-quick-start">Quick start</a> ·
<a href="#-privacy-by-design">Privacy</a> ·
<a href="#-build-from-source">Build from source</a>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/home-dark.png">
  <img src="docs/assets/home-light.png" width="860" alt="SoundQuill home screen: drop audio, video, subtitles or text to start reading">
</picture>

</div>

---

## Why SoundQuill

You recorded a two-hour interview. Or saved a lecture, a podcast, a long meeting. You *know* the answer you need is in there somewhere — but listening again takes two hours, and a wall of raw transcript isn't much better.

SoundQuill was built for that moment. Drop the file in, and it:

1. **Transcribes it on your own GPU** with FunASR models — nothing leaves your computer.
2. **Lays it out like a book you can skim**: a condensed version, the full text, key sentences, key points, and a mind map.
3. **Keeps every claim honest.** Each point, map node, and answer carries timestamp chips like `1:52–2:14`. Click one to jump to the original sentence and hear it.

The goal isn't a "summary you have to trust". It's a reader that lets you *check*.

## ✨ Features at a glance

| | |
|---|---|
| 🎙️ **Offline transcription** | SenseVoiceSmall (fast, default) or Fun-ASR-Nano (Chinese-focused, finer timestamps), running locally via FunASR + CUDA. |
| 📖 **Five ways to read** | Condensed · Full text · Key sentences · Key points · Mind map — switch with one click, same document. |
| 🔗 **Source-anchored everything** | Timestamp citations on points, map nodes and Q&A answers, all linked back to the original audio. |
| 🗺️ **Mind map, two layouts** | Horizontal hierarchy tree or card flow, with expand/collapse and "return to where I was reading". |
| 💬 **Ask the document** | A Q&A drawer that answers only from this file, with citations — and says so when the answer is limited. |
| 📥 **Bring what you have** | MP3, WAV, MP4, MKV, MOV, SRT, VTT, TXT, MD — or paste a transcript directly. |
| ⏯️ **Resumable long jobs** | Checkpointed transcription survives cancellation and restarts; finished results are never re-processed. |
| 🌗 **Light & dark, 中文 & English** | Follows your taste, toggled from the sidebar. |

## 📸 A quick tour

### Start with anything you've got

Drag in audio, video, subtitles or a text document — or paste a transcript. Everything you've opened stays in the library on the left, ready to reopen instantly.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/home-dark.png">
  <img src="docs/assets/home-light.png" width="820" alt="Home screen with the file library on the left and a drop zone accepting MP3, WAV, MP4, MKV, MOV, SRT, VTT, TXT and MD">
</picture>

<sub>The screenshot follows your GitHub theme — switch to dark mode to see the dark UI.</sub>

### Key points you can verify

Each key point comes with the time ranges it was drawn from. `+1` means more supporting passages; **原文 / Source** jumps straight into the transcript.

<img src="docs/assets/reader-points.png" width="820" alt="Key points view: numbered points, each with timestamp citation chips and a link to the source passage">

### See the structure, not just the words

The mind map turns a long recording into a navigable outline. Hover a node to preview the original sentence with its timestamp at the bottom of the window.

<img src="docs/assets/reader-map-tree.png" width="820" alt="Mind map in hierarchy-tree layout, with a source sentence preview and timestamp at the bottom">

### Ask, and get receipts

Open the Q&A drawer beside the full text and ask anything about *this* document. Answers stay grounded in the source and carry the same clickable citations.

<img src="docs/assets/qa-drawer.png" width="820" alt="Q&A drawer open next to the full text, showing a grounded answer with timestamp citations">

<sub>All screenshots use synthetic sample content shipped for testing.</sub>

## 🔒 Privacy by design

SoundQuill is local-first, not "local-ish".

- **Transcription never leaves your computer.** The speech worker loads models only from local folders (`trust_remote_code=False`, update checks disabled) and actively blocks FunASR's runtime package installer.
- **The app only talks to itself.** The backend listens on `127.0.0.1` and is owned by the desktop window — it shuts down with it.
- **AI analysis is opt-in, and yours.** Condensing, key points, mind maps and Q&A use an OpenAI-compatible HTTPS endpoint *you* choose. Nothing is sent until you configure it and explicitly allow text upload.
- **Your API key is never written to disk.** It lives in memory for the current session only; restarting clears it. Your saved results stay.
- **Your data stays in your profile** under `%LOCALAPPDATA%`. No accounts, no telemetry, no analytics.
- **Model downloads are your call.** If no local model is found, SoundQuill asks before downloading anything, verifies every file's SHA-256, and reuses models you already have.

Details: [PRIVACY.md](PRIVACY.md) · Report a vulnerability: [SECURITY.md](SECURITY.md)

## 🚀 Quick start

### Requirements

| | Minimum |
|---|---|
| OS | Windows 10 (21H2+) or Windows 11, x64 |
| GPU | NVIDIA GPU with CUDA — ~1.6 GB free VRAM for SenseVoiceSmall, ~2.2 GB for Fun-ASR-Nano |
| Media tools | [FFmpeg](https://ffmpeg.org/download.html) (`ffmpeg` and `ffprobe` on `PATH`) |
| Speech runtime | A Python environment with CUDA-enabled PyTorch and [FunASR](https://github.com/modelscope/FunASR) |
| Optional | An OpenAI-compatible HTTPS API for analysis and Q&A |

> No GPU? You can still import subtitles (SRT/VTT) or text and use every reading view.

### Install

1. Download `SoundQuill_<version>_x64-setup.exe` from [**Releases**](https://github.com/chemzi/soundquill/releases) and run it. The installer is small: it **doesn't** bundle models, PyTorch or FFmpeg.
2. On first launch, SoundQuill looks for speech models you already have (a previous SoundQuill install, `.local-runtime.json`, or the ModelScope / Hugging Face caches) and **reuses them without downloading**.
3. Open **Settings → Speech models** to download **SenseVoiceSmall** (default) or the optional **Fun-ASR-Nano**. Downloads require consent, resume after interruption, and verify each file with SHA-256.
4. If the panel still says no speech runtime was found, open `%LOCALAPPDATA%\SoundQuill-R11\runtime.json` in a text editor. Add `"asr_python": "D:/speech-venv/Scripts/python.exe"` using the full path to your CUDA/FunASR environment's Python. Keep the model fields already saved there. Select **Check for local models again**.
5. Drop in a file and start reading. To turn on analysis and Q&A, open **Settings → AI**, enter your endpoint, model and key, and allow text upload.

## 🛠️ Build from source

```powershell
git clone https://github.com/chemzi/soundquill.git
cd soundquill
npm ci
py -3.10 -m venv .venv; .\.venv\Scripts\pip install -r requirements-api.lock

# Point SoundQuill at your Python and local models
Copy-Item .local-runtime.example.json .local-runtime.json   # then edit the paths

npm run build
.\scripts\start.ps1           # browser mode at http://127.0.0.1:8765
```

Windows installer: `packaging/build-freeze.ps1` freezes the backend with PyInstaller, then `packaging/build-installer.ps1` produces the NSIS installer through Tauri. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full flow and tests.

## 🧱 How it works

```text
┌──────────────── Tauri 2 desktop shell (Rust) ────────────────┐
│  React 19 UI · reader · mind map · Q&A drawer                │
└───────────────┬──────────────────────────────────────────────┘
                │ http://127.0.0.1 (owned, loopback only)
┌───────────────▼──────────────────────────────────────────────┐
│  FastAPI backend (frozen Python sidecar)                     │
│  import · media checks (FFmpeg) · jobs & checkpoints · reader│
└───────┬───────────────────────────────────────┬──────────────┘
        │ killable worker process               │ opt-in, HTTPS, your key
┌───────▼────────────────────────┐   ┌──────────▼──────────────┐
│ FunASR on CUDA                 │   │ OpenAI-compatible API   │
│ SenseVoiceSmall / Fun-ASR-Nano │   │ (analysis & Q&A only)   │
└────────────────────────────────┘   └─────────────────────────┘
```

## ❓ FAQ

- **Does SoundQuill work completely offline?** Yes. Local audio and video transcription (SenseVoiceSmall and Fun-ASR-Nano via FunASR + CUDA), subtitle export (`SRT`, `VTT`, `TXT`, `JSON`), and playback work 100% offline with no account required. AI summarizing and Q&A are strictly opt-in.
- **How does SenseVoiceSmall compare to Fun-ASR-Nano and Whisper?** SenseVoiceSmall is the fast default (~1.6 GB VRAM, 20×+ real-time on an RTX 3070 Ti with native word-level timestamps). Fun-ASR-Nano (~2.2 GB VRAM) is optional for Chinese-focused recordings needing finer segmentation. Unlike raw Whisper CLI tools, SoundQuill pairs offline ASR with a five-view layered reader and clickable timestamp citations.
- **Can I use SoundQuill without an NVIDIA GPU?** Yes. You can drop in existing `SRT`, `VTT`, `TXT`, or `MD` files — or paste any transcript — to use the condensed view, key points, mind map, and source-cited Q&A on any Windows 10/11 PC.
- **Which languages and formats are supported?** The desktop UI switches between English and Simplified Chinese. Input supports `MP3`, `WAV`, `MP4`, `MKV`, `MOV`, `SRT`, `VTT`, `TXT`, and `MD`; transcription exports to `SRT`, `VTT`, `TXT`, and `JSON`.

## 🤝 Contributing

Bug reports, ideas and pull requests are welcome — please read [CONTRIBUTING.md](CONTRIBUTING.md) first. Please use only public or synthetic media in issues and tests; never attach private recordings or API keys.

## 📜 License

SoundQuill is released under the [MIT License](LICENSE).

Speech models, PyTorch, FunASR and FFmpeg are **not** bundled and remain under their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Icons are from [Fluent UI System Icons](https://github.com/microsoft/fluentui-system-icons) (MIT).

## 🙏 Acknowledgements

Inspired by [TextFold](https://github.com/chenxiachan/textfold) for its layered-reading and source-anchored navigation ideas (independently implemented here for audio and video transcripts).

[FunASR](https://github.com/modelscope/FunASR) and the [SenseVoice](https://github.com/FunAudioLLM/SenseVoice) / [Fun-ASR](https://github.com/FunAudioLLM/Fun-ASR) teams · [Tauri](https://tauri.app) · [React](https://react.dev) · [FastAPI](https://fastapi.tiangolo.com) · [FFmpeg](https://ffmpeg.org).

<div align="center"><sub>If SoundQuill saves you an afternoon of re-listening, a ⭐ helps others find it.</sub></div>
