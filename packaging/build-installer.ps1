param(
  [Parameter(Mandatory=$true)][string]$BuildRoot,
  [string]$PythonExe='',
  # Optional. Tauri runs it once per binary with %1 = file to sign, e.g.
  #   'signtool sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /sha1 <THUMBPRINT> "%1"'
  # Defaults to $env:SOUNDQUILL_SIGN_COMMAND. Unsigned builds are allowed but reported.
  [string]$SignCommand=$env:SOUNDQUILL_SIGN_COMMAND,
  [switch]$DebugProfile
)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$BuildRoot=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BuildRoot)
$python=if($PythonExe){$PythonExe}else{Join-Path $BuildRoot 'freeze-env\Scripts\python.exe'}
$backend=Join-Path $BuildRoot 'frozen\soundquill-backend\soundquill-backend.exe'
& $python -B scripts/build_provenance.py verify --marker (Join-Path $BuildRoot 'backend-build-provenance.json') --exe $backend --payload-root (Split-Path -Parent $backend)
if($LASTEXITCODE -ne 0){throw '冻结工件与当前源码不同，先重建冻结包。'}
foreach($required in @('LICENSE','THIRD_PARTY_NOTICES.md','packaging\installer-hooks.nsh')){
  if(!(Test-Path -LiteralPath (Join-Path $root $required))){throw "缺少 $required，拒绝构建发布安装包。"}
}
if(!(Test-Path -LiteralPath (Join-Path $BuildRoot 'third-party-notices\LICENSE.txt'))){throw '第三方声明未生成，先运行 build-freeze.ps1。'}
$stage=Join-Path $BuildRoot 'sidecar'
New-Item -ItemType Directory -Path $stage -Force | Out-Null
Copy-Item -LiteralPath $backend -Destination (Join-Path $stage 'soundquill-backend-x86_64-pc-windows-msvc.exe')
# tauri-utils normalizes away Windows drive prefixes. Stage only reviewed
# source/assets under BuildRoot and use relative resource paths.
$shadow=Join-Path $BuildRoot 'installer-source'
$shadowTauri=Join-Path $shadow 'src-tauri'
if(Test-Path -LiteralPath $shadow){
  $existing=Get-Item -LiteralPath $shadow
  if($existing.FullName -ne $shadow -or ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)){
    throw '安装包暂存目录不在构建根目录内。'
  }
  Remove-Item -LiteralPath $existing.FullName -Recurse -Force
}
New-Item -ItemType Directory -Path $shadowTauri -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $shadow 'packaging') -Force | Out-Null
foreach($folder in @('src','icons','capabilities')){
 $from=Join-Path $root ('src-tauri\'+$folder)
 if(Test-Path -LiteralPath $from){Copy-Item -LiteralPath $from -Destination $shadowTauri -Recurse -Force}
}
foreach($file in @('Cargo.toml','Cargo.lock','build.rs','tauri.conf.json')){Copy-Item -LiteralPath (Join-Path $root ('src-tauri\'+$file)) -Destination $shadowTauri -Force}
foreach($file in @('package.json','LICENSE','THIRD_PARTY_NOTICES.md')){Copy-Item -LiteralPath (Join-Path $root $file) -Destination $shadow -Force}
Copy-Item -LiteralPath (Join-Path $root 'packaging\installer-hooks.nsh') -Destination (Join-Path $shadow 'packaging') -Force
Copy-Item -LiteralPath (Join-Path $root 'dist') -Destination $shadow -Recurse -Force
# Static metadata (publisher, copyright, license page, NSIS options) lives in tauri.conf.json;
# this overlay only adds build-specific paths. Tauri merges it as a JSON Merge Patch.
$resources=@{'../../frozen/soundquill-backend/_internal/'='_internal/';'../../third-party-notices/'='third-party-notices/'}
$windows=@{}
if($SignCommand){$windows.signCommand=$SignCommand}
$bundle=@{active=$true;useLocalToolsDir=$true;targets=@('nsis');externalBin=@('../../sidecar/soundquill-backend');resources=$resources}
if($windows.Count){$bundle.windows=$windows}
$settings=@{build=@{beforeBuildCommand='';beforeDevCommand='';frontendDist='../dist'};bundle=$bundle}
$configFile=Join-Path $BuildRoot 'tauri-installer.json'
$configPath=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($configFile)
$configJson=$settings | ConvertTo-Json -Depth 8
[System.IO.File]::WriteAllText($configPath, $configJson + [Environment]::NewLine, [System.Text.UTF8Encoding]::new($false))
$env:CARGO_HOME=Join-Path $BuildRoot 'cargo-home'
$env:CARGO_TARGET_DIR=Join-Path $BuildRoot 'tauri-target'
$env:CARGO_NET_OFFLINE='true'
$buildProfile=if($DebugProfile){'debug'}else{'release'}
if(!$DebugProfile){
  # Rust panic locations can otherwise embed the builder's source and registry paths.
  $remap=@("--remap-path-prefix=$BuildRoot=/soundquill-build","--remap-path-prefix=$root=/soundquill-source")
  $env:CARGO_ENCODED_RUSTFLAGS=$remap -join [char]31
}
$exe=Join-Path $BuildRoot ("tauri-target\$buildProfile\soundquill.exe")
$marker=Join-Path $BuildRoot 'desktop-build-provenance.json'
$assets=@('--asset-root',$shadow,'--asset-root',(Join-Path $BuildRoot 'third-party-notices'),'--asset-root',(Split-Path -Parent $backend),'--asset-root',$stage,'--asset-file',$configFile,'--asset-ignore','src-tauri/gen/schemas/')
& $python -B scripts/build_provenance.py begin --marker $marker --exe $exe @assets
if($LASTEXITCODE -ne 0){throw '安装构建来源记录失败。'}
$tauriArgs=@('build','--config',$configFile,'--bundles','nsis')
if($DebugProfile){$tauriArgs=@('build','--debug','--config',$configFile,'--bundles','nsis')}
Push-Location -LiteralPath $shadow
try { & (Join-Path $root 'node_modules\.bin\tauri.cmd') @tauriArgs }
finally { Pop-Location }
if($LASTEXITCODE -ne 0){throw '安装包构建未成功；保留冻结工件，不声明安装包已交付。'}
& $python -B scripts/build_provenance.py finish --marker $marker --exe $exe @assets
if($LASTEXITCODE -ne 0){throw '安装构建来源不一致，未发布。'}
$bundleDir=Join-Path $BuildRoot ("tauri-target\$buildProfile\bundle\nsis")
$tauri=Get-Content -LiteralPath (Join-Path $shadowTauri 'tauri.conf.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$version=(Get-Content -LiteralPath (Join-Path $shadow 'package.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
$setup=Get-Item -LiteralPath (Join-Path $bundleDir "$($tauri.productName)_${version}_x64-setup.exe")
$hash=(Get-FileHash -Algorithm SHA256 -LiteralPath $setup.FullName).Hash.ToLowerInvariant()
[System.IO.File]::WriteAllText((Join-Path $bundleDir 'SHA256SUMS.txt'),"$hash  $($setup.Name)`n",[System.Text.UTF8Encoding]::new($false))
Copy-Item -LiteralPath (Join-Path $bundleDir 'SHA256SUMS.txt') -Destination $BuildRoot -Force
$signature=Get-AuthenticodeSignature -LiteralPath $setup.FullName
[pscustomobject]@{installer=$setup.FullName;size_mb=[math]::Round($setup.Length/1MB,1);sha256=$hash;profile=$buildProfile;signature=$signature.Status.ToString()} | ConvertTo-Json
if($signature.Status -ne 'Valid'){Write-Warning '安装包未签名或签名无效：只可作为内部测试包，不应作为公开发布。见 packaging/SIGNING.md。'}
