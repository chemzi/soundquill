$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$desktopExe=Join-Path $projectRoot 'dev-packages\v0.1.2\SoundQuill.exe'
if(!(Test-Path -LiteralPath $desktopExe)){throw '缺少开发包，请先运行 scripts/package-dev.ps1。'}
$env:SOUNDQUILL_PROJECT_ROOT=$projectRoot
# The desktop owns its backend; this script must not pre-start a shared API.
Start-Process -FilePath $desktopExe -WorkingDirectory $projectRoot
