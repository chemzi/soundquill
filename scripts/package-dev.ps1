param([switch]$NoBuild)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
if(!$NoBuild){
 $env:CARGO_HOME=Join-Path $projectRoot '.runtime\cargo'
 $env:CARGO_NET_OFFLINE='true'
 npm.cmd run tauri build -- --debug --no-bundle
 if($LASTEXITCODE -ne 0){throw '开发包构建失败，未发布新的入口。'}
}
$source=Join-Path $projectRoot 'src-tauri\target\debug\soundquill.exe'
if(!(Test-Path -LiteralPath $source)){throw '没有可复制的调试EXE。'}
$versionDir=Join-Path $projectRoot 'dev-packages\v0.1.2'
New-Item -ItemType Directory -Path $versionDir -Force | Out-Null
Copy-Item -LiteralPath $source -Destination (Join-Path $versionDir 'SoundQuill.exe')
Copy-Item -LiteralPath (Join-Path $projectRoot 'deliverables\v0.1.2\桌面开发包说明.txt') -Destination $versionDir
$revision=(git rev-parse HEAD).Trim()
$exe=Get-Item -LiteralPath (Join-Path $versionDir 'SoundQuill.exe')
$lockHashes=@{}
foreach($lock in @('package-lock.json','requirements-api.lock','src-tauri/Cargo.lock')){$lockHashes[$lock]=(Get-FileHash -LiteralPath (Join-Path $projectRoot $lock) -Algorithm SHA256).Hash}
@{version='0.1.2';commit=$revision;workingTreeClean=!(git status --porcelain);exeBytes=$exe.Length;exeSha256=(Get-FileHash -LiteralPath $exe.FullName -Algorithm SHA256).Hash;dependencyLockHashes=$lockHashes;kind='existing-Python development package';standalone=$false;modelsBundled=$false;guiVerified=$false} |
 ConvertTo-Json | Set-Content -LiteralPath (Join-Path $versionDir 'manifest.json') -Encoding utf8
Write-Output "开发入口：$($exe.FullName)"
