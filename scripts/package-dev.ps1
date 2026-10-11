param([switch]$NoBuild)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$config=Get-Content -LiteralPath '.local-runtime.json' -Raw | ConvertFrom-Json
$source=Join-Path $projectRoot 'src-tauri\target\debug\soundquill.exe'
$marker=Join-Path $projectRoot 'src-tauri\target\debug\build-provenance.json'
if(!$NoBuild){
 & $config.api_python -B scripts/build_provenance.py begin --marker $marker --exe $source
 $env:CARGO_HOME=Join-Path $projectRoot '.runtime\cargo'
 $env:CARGO_NET_OFFLINE='true'
 npm.cmd run tauri build -- --debug --no-bundle
 if($LASTEXITCODE -ne 0){throw '开发包构建失败，未发布新的入口。'}
 & $config.api_python -B scripts/build_provenance.py finish --marker $marker --exe $source
 if($LASTEXITCODE -ne 0){throw '构建来源不一致，未发布。'}
}
if(!(Test-Path -LiteralPath $source)){throw '没有可复制的调试EXE。'}
& $config.api_python -B scripts/build_provenance.py verify --marker $marker --exe $source
if($LASTEXITCODE -ne 0){throw '无法验证旧EXE的构建来源，未发布。'}
$version=(Get-Content -LiteralPath 'package.json' -Raw | ConvertFrom-Json).version
$versionDir=Join-Path $projectRoot ('dev-packages\v'+$version)
New-Item -ItemType Directory -Path $versionDir -Force | Out-Null
Copy-Item -LiteralPath $source -Destination (Join-Path $versionDir 'SoundQuill.exe')
$instructions=Join-Path $projectRoot ('deliverables\v'+$version+'\桌面开发包说明.txt')
if(Test-Path -LiteralPath $instructions){Copy-Item -LiteralPath $instructions -Destination $versionDir}
$provenance=Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
$revision=$provenance.validated_against_revision
$exe=Get-Item -LiteralPath (Join-Path $versionDir 'SoundQuill.exe')
$lockHashes=@{}
foreach($lock in @('package-lock.json','requirements-api.lock','src-tauri/Cargo.lock')){$lockHashes[$lock]=(Get-FileHash -LiteralPath (Join-Path $projectRoot $lock) -Algorithm SHA256).Hash}
@{version=$version;validatedAgainstCommit=$revision;buildRevision=$provenance.build_git_revision;workingTreeClean=!(git status --porcelain);exeBytes=$exe.Length;exeSha256=(Get-FileHash -LiteralPath $exe.FullName -Algorithm SHA256).Hash;dependencyLockHashes=$lockHashes;kind='existing-Python development package';standalone=$false;modelsBundled=$false;guiVerified=$false} |
 ConvertTo-Json | Set-Content -LiteralPath (Join-Path $versionDir 'manifest.json') -Encoding utf8
Write-Output "开发入口：$($exe.FullName)"
