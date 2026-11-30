param([string]$BuildRoot='G:\SoundQuill_Builds\v0.1.3_20261011',[string]$EngineHintsSource='',[switch]$EmptyEngineHints)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
$python=Join-Path $BuildRoot 'freeze-env\Scripts\python.exe'
if(!(Test-Path -LiteralPath $python)){throw '先按版本说明准备项目隔离冻结环境。'}
$env:PYTHONPATH=$root
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYINSTALLER_CONFIG_DIR=Join-Path $BuildRoot 'pyinstaller-cache'
$env:CARGO_HOME=Join-Path $BuildRoot 'cargo-home'
$env:CARGO_NET_OFFLINE='true'
& $python -B packaging/license_inventory.py --build-root $BuildRoot
if($LASTEXITCODE -ne 0){throw '许可记录失败，未冻结。'}
npm.cmd run build
if($LASTEXITCODE -ne 0){throw '前端构建失败，未冻结旧界面。'}
$marker=Join-Path $BuildRoot 'backend-build-provenance.json'
$exe=Join-Path $BuildRoot 'frozen\soundquill-backend\soundquill-backend.exe'
$hints=Join-Path $BuildRoot 'runtime-hints.json'
if($EmptyEngineHints){& $python -B packaging/runtime_hints.py $hints --empty}
elseif($EngineHintsSource){& $python -B packaging/runtime_hints.py $hints --source $EngineHintsSource}
else{& $python -B packaging/runtime_hints.py $hints}
if($LASTEXITCODE -ne 0){throw '本机环境提示生成失败，未冻结。'}
& $python -B scripts/build_provenance.py begin --marker $marker --exe $exe --asset-file $hints
& $python -B -m PyInstaller --noconfirm --onedir --name soundquill-backend --distpath (Join-Path $BuildRoot 'frozen') --workpath (Join-Path $BuildRoot 'freeze-work') --specpath (Join-Path $BuildRoot 'spec') --paths $root --add-data ((Join-Path $root 'backend/asr_worker.py')+';workers') --add-data ((Join-Path $root 'backend/asr_checkpoint.py')+';workers') --add-data ((Join-Path $root 'backend/asr_pause_boundary.py')+';workers') --add-data ((Join-Path $root 'backend/windows_asr_job.py')+';workers') --add-data ((Join-Path $root 'dist')+';dist') --add-data ((Join-Path $root 'backend/media_integrity.py')+';backend') --add-data ($hints+';.') --hidden-import backend.summary_worker --collect-submodules uvicorn --exclude-module torch --exclude-module torchaudio --exclude-module funasr --exclude-module transformers --exclude-module numpy --exclude-module pytest packaging/backend_entry.py
if($LASTEXITCODE -ne 0){throw '冻结失败，未发布。'}
& $python -B scripts/build_provenance.py finish --marker $marker --exe $exe --payload-root (Split-Path -Parent $exe) --asset-file $hints
if($LASTEXITCODE -ne 0){throw '冻结期间源码改变，未发布。'}
