; SoundQuill NSIS hooks for the Tauri 2 bundler (bundle.windows.nsis.installerHooks).
; Keep the installer lightweight: no models, runtimes or downloads happen here.
; Speech-model detection and the consented download run inside the app on first launch.
;
; Verified against: tauri-bundler 2.x installer.nsi, which declares the globals
; $DeleteAppDataCheckboxState and $UpdateMode. Re-check them when upgrading Tauri.

!macro NSIS_HOOK_PREINSTALL
  ; Nothing to do: Tauri already asks the user to close a running SoundQuill.
  ; The backend sidecar and ASR workers run inside a Windows Job Object and exit with the app.
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ; Show the bundled notices next to the app (installed as resources under third-party-notices\).
  DetailPrint "Third-party notices: $INSTDIR\third-party-notices\THIRD_PARTY_NOTICES.txt"
!macroend

!macro NSIS_HOOK_PREUNINSTALL
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  ; Tauri handles the WebView2 folder. The library is shared with older SoundQuill installs.
!macroend
