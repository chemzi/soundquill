# Third-Party Notices

SoundQuill (听见) is licensed under the [MIT License](LICENSE). It is built on, and in places distributes, software written by others. This file lists those components, what each one is used for, and whether it **ships inside the Windows installer**.

> **Which list is authoritative?** Every installer build runs `packaging/license_inventory.py`, which reads the actual packages in the build environment and writes `third-party-notices/inventory.json`, `THIRD_PARTY_NOTICES.txt`, and the full upstream license texts under `third-party-notices/licenses/`. Those files are installed next to the app at `<install dir>\third-party-notices\`. **If this summary and the generated inventory disagree, the generated inventory is correct.** This summary was written from `package-lock.json`, `src-tauri/Cargo.lock`, `requirements-api.lock` and `requirements-freeze.lock` on branch `release/1.3.2-desktop`.

## 1. Distributed in the installer

### 1.1 Desktop shell (Rust, compiled into `soundquill.exe`)

Direct dependencies from `src-tauri/Cargo.toml`:

| Crate | Version | License |
|---|---|---|
| tauri | 2.12.3 | Apache-2.0 OR MIT |
| tauri-build *(build only)* | 2.7.2 | Apache-2.0 OR MIT |
| serde | 1.0.229 | MIT OR Apache-2.0 |
| serde_json | 1.0.152 | MIT OR Apache-2.0 |
| windows-sys | 0.61.2 | MIT OR Apache-2.0 |

`Cargo.lock` resolves **407 packages** in total (including tao, wry and webview2-com). Nearly all are MIT and/or Apache-2.0. Ones that need a closer look:

| Crate | License | Notes |
|---|---|---|
| cssparser 0.37.0, selectors 0.38.0, dtoa-short 0.3.5 | MPL-2.0 | Come in through `dom_query`, which tauri-utils uses for HTML processing. Distributed unmodified. Their source is on crates.io. |
| option-ext 0.2.0 | MPL-2.0 | Comes in through `dirs-sys`. Unmodified. |
| unicode-ident 1.0.26 | (MIT OR Apache-2.0) AND Unicode-3.0 | Unicode data license notice is included. |
| r-efi | MIT OR Apache-2.0 OR LGPL-2.1-or-later | Distributed under MIT. Not compiled for Windows targets. |

MPL-2.0 is a file-level copyleft. Using these crates unmodified in an MIT-licensed binary is allowed, provided their notices are reproduced and their source stays available. The generated `third-party-notices/` folder does the first part, and crates.io does the second. If you ever **modify** one of these crates, you must publish the modified files under MPL-2.0.

### 1.2 User interface (JavaScript, bundled into `dist/`)

| Package | Version | License |
|---|---|---|
| react | 19.3.0 | MIT |
| react-dom | 19.3.0 | MIT |
| scheduler *(dependency of react-dom)* | 0.28.0 | MIT |
| @tauri-apps/api | 2.12.3 | Apache-2.0 OR MIT |
| Tailwind CSS *(generated CSS, including its preflight base styles)* | 4.3.3 | MIT |
| [Fluent UI System Icons](https://github.com/microsoft/fluentui-system-icons) *(vendored SVGs in `src/assets/icons/`)* | — | MIT, © Microsoft Corporation (see `src/assets/icons/LICENSE-MIT.txt`) |

Build-only tools are **not** shipped: vite, @vitejs/plugin-react, @tailwindcss/vite, @tauri-apps/cli, lightningcss (MPL-2.0), detect-libc, graceful-fs, picocolors, source-map-js and their dependencies.

### 1.3 Local backend (Python, frozen with PyInstaller into `soundquill-backend.exe` + `_internal/`)

| Package | Version | License |
|---|---|---|
| CPython runtime and standard library | 3.10.x | PSF-2.0. Python's `LICENSE.txt` also covers bundled OpenSSL, SQLite, libffi, zlib and others. |
| fastapi | 0.143.0 | MIT |
| starlette | 1.7.0 | BSD-3-Clause |
| uvicorn | 0.54.0 | BSD-3-Clause |
| pydantic / pydantic_core | 2.14.0 / 2.50.0 | MIT |
| annotated-types | 0.8.0 | MIT |
| annotated-doc | 0.0.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.4 | MIT |
| anyio | 4.15.1 | MIT |
| exceptiongroup | 1.3.1 | MIT |
| idna | 3.20 | BSD-3-Clause |
| h11 | 0.16.0 | MIT |
| click | 8.5.0 | BSD-3-Clause |
| colorama | 0.4.6 | BSD-3-Clause |
| httpx | 0.28.1 | BSD-3-Clause |
| httpcore | 1.0.9 | BSD-3-Clause |
| certifi | 2026.7.22 | MPL-2.0. The Mozilla CA bundle is distributed unmodified. |
| python-multipart | 0.0.32 | Apache-2.0 |
| srt | 3.5.3 | MIT |
| opentelemetry-api | 1.45.1 | Apache-2.0 |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| tomli | 2.5.0 | MIT |
| PyInstaller bootloader | 6.22.3 | GPL-2.0-or-later **with the PyInstaller bootloader exception**, which allows distributing frozen apps under any license |
| pyinstaller-hooks-contrib runtime hooks | 2026.8 | Apache-2.0 |
| pywin32-ctypes | 0.2.3 | BSD-3-Clause |

Test and build tools that are excluded from the frozen backend: pytest, pluggy, iniconfig, Pygments, altgraph, pefile, setuptools. The freeze command also explicitly excludes `torch`, `torchaudio`, `funasr`, `transformers` and `numpy`.

The [Fun-ASR-Nano integration code](packaging/model-code/fun-asr-nano-code/NOTICE) ships with the backend under Apache-2.0. The accompanying license and modification notice are included in the installer.

## 2. Not distributed — installed or downloaded separately by the user

SoundQuill uses these components at runtime, but the installer **does not contain them**. You get them from upstream under their own terms.

| Component | Used for | License (verify upstream) |
|---|---|---|
| [FFmpeg](https://ffmpeg.org) (`ffmpeg`, `ffprobe`) | Media probing, audio extraction, playback proxy | LGPL-2.1-or-later, or GPL-2.0-or-later depending on how the build you install was configured. SoundQuill runs it as a separate process and does not link to it. |
| [PyTorch](https://pytorch.org) (CUDA build) | Speech worker runtime | BSD-3-Clause style. The CUDA runtime falls under NVIDIA's EULA. |
| [FunASR](https://github.com/modelscope/FunASR) | Speech recognition toolkit | MIT |
| soundfile / libsndfile, numpy | Audio I/O in the speech worker | BSD-3-Clause / LGPL-2.1-or-later / BSD-3-Clause |
| [SenseVoiceSmall](https://github.com/FunAudioLLM/SenseVoice) model weights | Default speech model | Released under the FunASR model license (`MODEL_LICENSE` in the upstream repository). Read it before redistributing the weights. |
| [Fun-ASR-Nano](https://huggingface.co/FunAudioLLM/Fun-ASR-Nano-2512) model weights | Optional speech model | The upstream model and Qwen3-0.6B component use Apache-2.0. |
| Microsoft Edge WebView2 Runtime | Renders the desktop UI | Microsoft software license. Ships with Windows 11, or is installed by the WebView2 bootstrapper. |

The download panel links to the applicable upstream license. The download receipt records the model source and revision alongside the weights. Nano also includes its model cards and Qwen3 license file.

## 3. Optional online services

When you enable AI analysis, SoundQuill sends text to an OpenAI-compatible endpoint **that you configure**. That service's terms and privacy policy are between you and its provider. See [PRIVACY.md](PRIVACY.md).

---

*Trademarks belong to their respective owners. Naming a project here does not imply that it endorses SoundQuill.*
