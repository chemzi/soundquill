param(
  [Parameter(Mandatory=$true)][string]$BuildRoot,
  [string]$PythonExe='',
  [string]$EngineHintsSource='',
  [switch]$EmptyEngineHints
)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$BuildRoot=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BuildRoot)
$python=if($PythonExe){$PythonExe}else{Join-Path $BuildRoot 'freeze-env\Scripts\python.exe'}
if(!(Test-Path -LiteralPath $python)){throw '先按 CONTRIBUTING.md 准备项目隔离冻结环境（freeze-env）。'}
if(!(Test-Path -LiteralPath (Join-Path $root 'LICENSE'))){throw '缺少根目录 LICENSE，拒绝构建发布包。'}
$env:PYTHONPATH=$root
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYINSTALLER_CONFIG_DIR=Join-Path $BuildRoot 'pyinstaller-cache'
$env:CARGO_HOME=Join-Path $BuildRoot 'cargo-home'
$env:CARGO_NET_OFFLINE='true'
# --strict: a shipped component without license expression/notice stops the build.
& $python -B packaging/license_inventory.py --build-root $BuildRoot --strict
if($LASTEXITCODE -ne 0){throw '许可记录不完整，未冻结。见上方 needs_review。'}
# The shipped manifest must parse; unpinned entries are allowed (download stays disabled for them).
& $python -B -c "import sys;sys.path.insert(0,'.');from backend.model_setup import load_manifest;load_manifest('packaging/models.manifest.json')"
if($LASTEXITCODE -ne 0){throw '模型清单无效，未冻结。'}
npm.cmd run build
if($LASTEXITCODE -ne 0){throw '前端构建失败，未冻结旧界面。'}
$marker=Join-Path $BuildRoot 'backend-build-provenance.json'
$exe=Join-Path $BuildRoot 'frozen\soundquill-backend\soundquill-backend.exe'
$hints=Join-Path $BuildRoot 'runtime-hints.json'
# Public releases must not carry the maintainer's local engine paths: default to empty hints.
if($EngineHintsSource){& $python -B packaging/runtime_hints.py $hints --source $EngineHintsSource}
else{& $python -B packaging/runtime_hints.py $hints --empty}
if($LASTEXITCODE -ne 0){throw '本机环境提示生成失败，未冻结。'}
$manifest=Join-Path $root 'packaging\models.manifest.json'
& $python -B scripts/build_provenance.py begin --marker $marker --exe $exe --asset-file $hints --asset-file $manifest
if($LASTEXITCODE -ne 0){throw '冻结来源记录失败。'}
& $python -B -m PyInstaller --noconfirm --onedir --name soundquill-backend --distpath (Join-Path $BuildRoot 'frozen') --workpath (Join-Path $BuildRoot 'freeze-work') --specpath (Join-Path $BuildRoot 'spec') --paths $root `
  --add-data ((Join-Path $root 'backend/asr_worker.py')+';workers') --add-data ((Join-Path $root 'backend/asr_checkpoint.py')+';workers') --add-data ((Join-Path $root 'backend/asr_pause_boundary.py')+';workers') --add-data ((Join-Path $root 'backend/windows_asr_job.py')+';workers') `
  --add-data ((Join-Path $root 'dist')+';dist') --add-data ((Join-Path $root 'backend/media_integrity.py')+';backend') --add-data ($hints+';.') `
  --add-data ($manifest+';packaging') --add-data ((Join-Path $root 'packaging/model-code')+';packaging/model-code') `
  --hidden-import backend.summary_worker --hidden-import backend.model_setup --collect-submodules uvicorn `
  --exclude-module torch --exclude-module torchaudio --exclude-module funasr --exclude-module transformers --exclude-module numpy --exclude-module pytest `
  packaging/backend_entry.py
if($LASTEXITCODE -ne 0){throw '冻结失败，未发布。'}
& $python -B scripts/build_provenance.py finish --marker $marker --exe $exe --payload-root (Split-Path -Parent $exe) --asset-file $hints --asset-file $manifest
if($LASTEXITCODE -ne 0){throw '冻结期间源码改变，未发布。'}
