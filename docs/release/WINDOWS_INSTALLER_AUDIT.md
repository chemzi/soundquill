# Windows installer compliance audit

**Scope:** `src-tauri/tauri.conf.json`, `packaging/license_inventory.py` and how the two scripts that call them (`build-freeze.ps1`, `build-installer.ps1`) produce the NSIS installer.
**Source:** branch `release/1.3.2-desktop` @ `41b1399`. **Date:** 2026-11-30. **Method:** static read of the source. Nothing was built or installed.

The release integration keeps version **1.3.4**, uses the `SoundQuill` installer identity, and preserves the shared library and model folders on uninstall. See [build instructions](../../CONTRIBUTING.md#building-the-windows-installer) and [signing instructions](../../packaging/SIGNING.md) for the current workflow.

## Summary

| # | Area | Finding | Severity | Fixed in |
|---|---|---|---|---|
| A1 | License | No root `LICENSE`. The installer shows no license page, and notices say *"application distribution license not selected"*. | **Blocker** | `LICENSE`; `bundle.licenseFile`; inventory header |
| A2 | Identity | `productName` is `"SoundQuill R11 Candidate"` and `identifier` is `com.soundquill.r11candidate`. These are candidate names, and they become the Start-menu name, install folder and uninstall entry. | **Blocker** | `tauri.conf.json` |
| A3 | Version | Branch says **1.3.2**, but `package.json`, `Cargo.toml`, `tauri.conf.json` and `FastAPI(version=…)` all say **1.3.4**. | **Blocker** (decision needed) | `version: "../package.json"` removes one copy. You still need to choose the number. |
| A4 | Metadata | No `publisher`, `copyright`, `homepage`, `shortDescription`/`longDescription` or `category`. The EXE properties and the Apps & Features entry are blank or show defaults. | High | `tauri.conf.json` |
| A5 | Build profile | `build-installer.ps1` runs `tauri build --debug`. Debug binaries are larger and slower, and the debug WebView allows devtools. | High | `build-installer.ps1` (release by default; `-DebugProfile` to opt in) |
| A6 | Signing | No signing configuration or process. SmartScreen will warn on every download. | High | `signCommand` hook + `packaging/SIGNING.md` |
| A7 | WebView2 | `webviewInstallMode: skip`. On a Windows 10 machine without WebView2 the app opens to a blank window or fails. | High | `downloadBootstrapper` (adds about 0 MB; fetches only if missing) |
| A8 | Notices — JS | Only `react`, `react-dom` and `@tauri-apps/api` are collected. **`scheduler`** (bundled by react-dom), **Tailwind CSS** (its generated CSS ships in `dist/`) and the vendored **Fluent UI icons** (MIT, Microsoft) are missing. | High | `license_inventory.py` (walks `package-lock.json` runtime deps + embedded-output list + vendored list) |
| A9 | Notices — stale | The output folder is reused between builds, so licenses for removed dependencies can linger. | Medium | Output folder is cleaned on each run |
| A10 | Notices — gating | The script prints `missing_notice_files` but always exits 0, so a release can ship incomplete notices. | Medium | `--strict` + `packaging/notice-exemptions.json` (with a reason for each entry) |
| A11 | Notices — Python | Python version is hard-coded as `3.10.7`. `LICENCE` (British spelling) and `COPYRIGHT` files are missed. Build-only tools (pytest, setuptools, …) are mixed in with shipped packages. | Medium | Detects `sys.version_info`; wider filename match; `scope` field per item |
| A12 | MPL-2.0 | `cssparser`, `selectors`, `dtoa-short` (via `dom_query`) and `option-ext` (via `dirs-sys`) are MPL-2.0. They are fine unmodified, but they must be listed and their source must stay available. | Info | Listed in `THIRD_PARTY_NOTICES.md`. Never patch these crates locally without publishing the patch. |
| A13 | PyInstaller | Bootloader is GPL-2.0-or-later **with the bootloader exception**. It is already noted correctly. | Info | Kept, and labeled per item |
| A14 | Runtime hints | `build-freeze.ps1` embeds the maintainer's local engine paths (`runtime-hints.json`) by default. A public installer would leak those paths, which can include a username. | **High (privacy)** | Defaults to `--empty`; `-EngineHintsSource` stays available for private builds |
| A15 | CSP | The production CSP allows the dev server (`127.0.0.1:1420`, `ws://…:1420`). | Low | Moved to `devCsp` |
| A16 | Uninstall | Tauri's *Delete app data* checkbox removes the WebView folder named after the identifier. | Info | The public installer preserves the shared library and models in `%LOCALAPPDATA%\SoundQuill-R11`, including when the checkbox is selected. |
| A17 | Review script | `scripts/review_installer_candidate.py` hard-codes a debug installer from an older version. | Low | The script resolves profile, identity and version from the supplied build root. |
| A18 | Languages | NSIS offers SimpChinese and English but has no selector. | Low | `displayLanguageSelector: true` |

## NSIS license display

Tauri 2's NSIS template adds a license page when `bundle.licenseFile` is set. The patched config sets `"licenseFile": "../LICENSE"` (relative to `src-tauri/`), and `build-installer.ps1` now copies `LICENSE` into the staged `installer-source/`, so the relative path resolves. If `LICENSE` is missing the build stops.

## Third-party notices bundling (already sound, kept)

`build-installer.ps1` installs `<build>/third-party-notices/` as a resource folder at `<install dir>\third-party-notices\`, and `review_installer_candidate.py` hash-checks it against the extracted installer. That design is good. The changes:

- The folder now also contains `LICENSE.txt` (SoundQuill MIT) and `THIRD_PARTY_NOTICES.md`.
- Its content is complete (A8–A11).
- The NSIS post-install step prints its path.

## Publisher / copyright metadata

| Field | Value set | Where it shows |
|---|---|---|
| `publisher` | `chemzi` | Apps & Features "Publisher"; must match the signing cert subject |
| `copyright` | `Copyright (c) 2026 chemzi and SoundQuill contributors. Released under the MIT License.` | EXE → Properties → Details |
| `homepage` | `https://github.com/chemzi/soundquill` | Apps & Features "Support link" |
| `productName` | `SoundQuill` | Start menu, install folder, uninstall entry |
| `identifier` | `io.github.chemzi.soundquill` | Registry key, WebView2 data folder |

> ⚠️ **Decision for you:** `chemzi` is used as the copyright holder and publisher because it's the repository owner. If you want your legal name or another entity there, change it in `LICENSE`, `tauri.conf.json` (`publisher` and `copyright`) and the signing certificate, and keep all three identical.

> Changing `identifier` and `productName` gives the release a separate Windows install identity. Both versions use `%LOCALAPPDATA%\SoundQuill-R11` for the library and speech settings.

## Code-signing readiness

See [SIGNING.md](../../packaging/SIGNING.md) for the pre-release checklist and signing options.

## Pinned speech-model downloads

- SenseVoiceSmall uses the same required payload at [ModelScope `7bf4524`](https://www.modelscope.cn/models/iic/SenseVoiceSmall/files) and [Hugging Face `3847d57`](https://huggingface.co/FunAudioLLM/SenseVoiceSmall/tree/3847d57b6bdf2dd8875cb1508d2af43d80a16bf7).
- Fun-ASR-Nano uses [ModelScope `05201c4`](https://www.modelscope.cn/models/FunAudioLLM/Fun-ASR-Nano-2512/files). The Qwen checkpoint and license use [Qwen3-0.6B `09b42ca`](https://www.modelscope.cn/models/Qwen/Qwen3-0.6B/files). The Hugging Face Nano release has a different weight file.
- The worker's three reviewed helpers are bundled with their Apache-2.0 license and [modification notice](../../packaging/model-code/fun-asr-nano-code/NOTICE). The manifest pins the model files and bundled helper hashes.

## Not covered here

- **FFmpeg:** not bundled; the user installs it. If you ever bundle it, use an LGPL build, ship its license and source offer, and update the notices.
- **Model weights:** downloaded separately after consent. The consent panel links to the upstream terms, and the download records its source and revision.
- **WebView2:** Microsoft redistributable terms cover the bootstrapper.
