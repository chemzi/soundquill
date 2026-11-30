# Code signing (Windows) — readiness checklist

Unsigned installers work, but Windows SmartScreen shows *"Windows protected your PC"* and many users stop there. Sign every public release.

## 1. Choose how to sign

| Option | Cost | Notes |
|---|---|---|
| **SignPath Foundation** (free for OSS) | Free | Signing runs in their CI integration. Requires a public repo, an OSI license (MIT ✓) and reproducible builds from CI. |
| **Azure Trusted Signing** | Low monthly fee | Uses a cloud HSM, so there is no USB token. Use it through `trusted-signing-cli` as Tauri's `signCommand`. Requires identity validation. |
| OV / EV certificate from a CA | Yearly fee | The key lives on a hardware token (required since 2023). EV no longer bypasses SmartScreen automatically. |

The certificate subject (publisher) **must match** `bundle.publisher` in `src-tauri/tauri.conf.json` (currently `chemzi`). Change one or the other so they agree.

## 2. Wire it into the build

`packaging/build-installer.ps1` accepts `-SignCommand`, or reads the `SOUNDQUILL_SIGN_COMMAND` environment variable. Tauri runs the command for the app exe, the sidecar (`externalBin`) and the NSIS installer, replacing `%1` with the file path each time.

```powershell
# signtool + hardware token / local cert store
$env:SOUNDQUILL_SIGN_COMMAND = 'signtool sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /sha1 <CERT_THUMBPRINT> "%1"'

# Azure Trusted Signing
$env:SOUNDQUILL_SIGN_COMMAND = 'trusted-signing-cli -e https://<region>.codesigning.azure.net -a <account> -c <profile> -d "SoundQuill" "%1"'

.\packaging\build-installer.ps1 -BuildRoot D:\sq-build
```

## 3. Checklist before publishing a release

- [ ] Release profile build (no `-DebugProfile`); the version in `package.json` matches the Git tag
- [ ] `soundquill.exe`, `soundquill-backend.exe` and `SoundQuill_<ver>_x64-setup.exe` all report `Valid` in `Get-AuthenticodeSignature`
- [ ] `signtool verify /pa /all <file>` passes, and each signature is **timestamped** (RFC 3161), so it outlives the certificate
- [ ] SHA-256 digest algorithm (`bundle.windows.digestAlgorithm = "sha256"`)
- [ ] `SHA256SUMS.txt` (written by the build script) is attached to the GitHub release
- [ ] Signing secrets live only in CI secrets or a protected GitHub Environment, never in the repo, `tauri-installer.json` or logs
- [ ] The installer shows the MIT license page, the right publisher, and `third-party-notices\` under the install folder
- [ ] Install, launch, uninstall (with and without *Delete application data*) tested on a clean Windows 10 VM and a clean Windows 11 VM
- [ ] `models.manifest.json` pinned (`pin_model_manifest.py`) and the consented download tested end to end from each source

## 4. Notes

- Files inside `_internal\` (Python DLLs and `.pyd` modules) come from upstream and are mostly signed by their vendors, or not at all. That is normal for PyInstaller apps. The signed launcher and installer are what SmartScreen and users check.
- New certificates build SmartScreen reputation over time. Expect warnings to fade only after a number of downloads.
