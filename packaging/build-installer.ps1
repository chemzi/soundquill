param([string]$BuildRoot='G:\SoundQuill_Builds\v0.1.3_20261011')
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$python=Join-Path $BuildRoot 'freeze-env\Scripts\python.exe'
$backend=Join-Path $BuildRoot 'frozen\soundquill-backend\soundquill-backend.exe'
& $python -B scripts/build_provenance.py verify --marker (Join-Path $BuildRoot 'backend-build-provenance.json') --exe $backend --payload-root (Split-Path -Parent $backend)
if($LASTEXITCODE -ne 0){throw '冻结工件与当前源码不同，先重建冻结包。'}
$stage=Join-Path $BuildRoot 'sidecar'
New-Item -ItemType Directory -Path $stage -Force | Out-Null
Copy-Item -LiteralPath $backend -Destination (Join-Path $stage 'soundquill-backend-x86_64-pc-windows-msvc.exe')
# tauri-utils normalizes away Windows drive prefixes. Stage only reviewed
# source/assets in the authorized G folder and use relative resource paths.
$shadow=Join-Path $BuildRoot 'installer-source'
$shadowTauri=Join-Path $shadow 'src-tauri'
New-Item -ItemType Directory -Path $shadowTauri -Force | Out-Null
foreach($folder in @('src','icons','capabilities')){
 $from=Join-Path $root ('src-tauri\'+$folder)
 if(Test-Path -LiteralPath $from){Copy-Item -LiteralPath $from -Destination $shadowTauri -Recurse -Force}
}
foreach($file in @('Cargo.toml','Cargo.lock','build.rs','tauri.conf.json')){Copy-Item -LiteralPath (Join-Path $root ('src-tauri\'+$file)) -Destination $shadowTauri -Force}
Copy-Item -LiteralPath (Join-Path $root 'package.json') -Destination $shadow -Force
Copy-Item -LiteralPath (Join-Path $root 'dist') -Destination $shadow -Recurse -Force
$resources=@{'../../frozen/soundquill-backend/_internal/'='_internal/';'../../third-party-notices/'='third-party-notices/'}
$settings=@{build=@{beforeBuildCommand='';beforeDevCommand='';frontendDist='../dist'};bundle=@{active=$true;useLocalToolsDir=$true;targets=@('nsis');externalBin=@('../../sidecar/soundquill-backend');resources=$resources;windows=@{webviewInstallMode=@{type='skip'};nsis=@{installMode='currentUser';languages=@('SimpChinese','English')}}}}
$configFile=Join-Path $BuildRoot 'tauri-installer.json'
$configPath=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($configFile)
$configJson=$settings | ConvertTo-Json -Depth 8
[System.IO.File]::WriteAllText($configPath, $configJson + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
$env:CARGO_HOME=Join-Path $BuildRoot 'cargo-home'
$env:CARGO_TARGET_DIR=Join-Path $BuildRoot 'tauri-target'
$env:CARGO_NET_OFFLINE='true'
$exe=Join-Path $BuildRoot 'tauri-target\debug\soundquill.exe'
$marker=Join-Path $BuildRoot 'desktop-build-provenance.json'
$assets=@('--asset-root',$shadow,'--asset-root',(Join-Path $BuildRoot 'third-party-notices'),'--asset-root',(Split-Path -Parent $backend),'--asset-root',$stage,'--asset-file',$configFile,'--asset-ignore','src-tauri/gen/schemas/')
& $python -B scripts/build_provenance.py begin --marker $marker --exe $exe @assets
Push-Location -LiteralPath $shadow
try { & (Join-Path $root 'node_modules\.bin\tauri.cmd') build --debug --config $configFile --bundles nsis }
finally { Pop-Location }
if($LASTEXITCODE -ne 0){throw '安装包构建未成功；保留冻结工件，不声明安装包已交付。'}
& $python -B scripts/build_provenance.py finish --marker $marker --exe $exe @assets
if($LASTEXITCODE -ne 0){throw '安装构建来源不一致，未发布。'}
