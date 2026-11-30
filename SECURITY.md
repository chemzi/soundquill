# Security Policy · 安全策略

## Supported versions

| Version | Supported |
|---|---|
| Latest release on [Releases](https://github.com/chemzi/soundquill/releases) | ✅ |
| Older releases and `*-candidate` / `R11` builds | ❌ Please upgrade |

## Reporting a vulnerability

**Please don't open a public issue for security problems.**

Report privately through GitHub: go to **[Security → Report a vulnerability](https://github.com/chemzi/soundquill/security/advisories/new)**. Maintainers: enable *Private vulnerability reporting* under *Settings → Code security* before the first public release.

Please include:

- the affected version (shown in the window title, for example `听见 · 1.3.x`) and your Windows version
- steps to reproduce, using **synthetic or public media only**
- the impact you observed or expect

Please **don't** include real API keys, private recordings or personal transcripts. If a key leaked, revoke it with your provider right away.

This is a personal, volunteer-maintained project. We aim to acknowledge reports within **7 days** and to agree a disclosure timeline with you. Once a fix ships, we will credit you unless you ask us not to.

## In scope

- The backend becoming reachable from anywhere other than `127.0.0.1`, or a page that isn't SoundQuill's being able to drive the local API
- API keys being written to disk or logs, or sent anywhere other than the endpoint you configured
- Text being sent for analysis without the user's consent
- Path traversal or arbitrary file read/write through import, export, "reveal in folder" or trash actions
- The model downloader accepting files that fail SHA-256 verification, writing outside the chosen model folder, or following redirects to non-HTTPS URLs
- Installer or update integrity problems in official release artifacts

## Out of scope

- Vulnerabilities in FFmpeg, PyTorch, FunASR, model weights or WebView2 themselves. Please report those upstream; we will still update our pins.
- Attacks that need prior local administrator access or physical access to an unlocked machine
- The behaviour of third-party AI endpoints you choose to configure

## Hardening already in place

- A strict Content Security Policy in the desktop WebView. The Tauri capability set is `core:default` only, with no shell or filesystem plugins.
- The backend binds to loopback only and is owned by the desktop process. It is shut down when the app exits, and a Windows Job Object ends any remaining child processes.
- The speech worker blocks package installation and remote code (`trust_remote_code=False`). Fun-ASR-Nano's alignment code is pinned by SHA-256.
- The analysis endpoint must be HTTPS without embedded credentials. The key is held in memory only.

---

## 简体中文摘要

**请不要在公开 Issue 中报告安全问题。** 请通过 GitHub 的 **[Security → Report a vulnerability](https://github.com/chemzi/soundquill/security/advisories/new)** 私下提交。报告中请写明版本号、系统版本和复现步骤，复现时**只使用合成或公开的媒体**；切勿附上真实 API 密钥或私人录音。我们会尽量在 7 天内确认收到，并与你商定披露时间。
