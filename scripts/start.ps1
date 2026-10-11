param([switch]$Desktop,[switch]$NoOpen)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
if(!(Test-Path -LiteralPath '.local-runtime.json')){throw '请先按用户测试说明配置 .local-runtime.json'}
$config=Get-Content -LiteralPath '.local-runtime.json' -Raw | ConvertFrom-Json
$apiPython=$config.api_python
if(!$apiPython -or !(Test-Path -LiteralPath $apiPython)){throw 'api_python 尚未配置'}
$env:PYTHONPATH=(Join-Path $projectRoot '.runtime\site-packages')+';'+$projectRoot
$env:PYTHONDONTWRITEBYTECODE='1'
if($Desktop){
 $env:CARGO_HOME=Join-Path $projectRoot '.runtime\cargo'
 $env:SOUNDQUILL_PROJECT_ROOT=$projectRoot
 npm.cmd run tauri dev
 exit $LASTEXITCODE
}
New-Item -ItemType Directory -Path 'data' -Force | Out-Null
$existing=$null
try{$existing=Invoke-RestMethod 'http://127.0.0.1:8765/api/health'}catch{}
if(!$existing){
 $process=Start-Process -FilePath $apiPython -ArgumentList '-B','-m','uvicorn','backend.app:app','--host','127.0.0.1','--port','8765','--no-access-log' -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $projectRoot 'data\api.stdout.log') -RedirectStandardError (Join-Path $projectRoot 'data\api.stderr.log')
 Set-Content -LiteralPath 'data\api.pid' -Value $process.Id
 @{pid=$process.Id;startTimeTicks=$process.StartTime.ToUniversalTime().Ticks} | ConvertTo-Json | Set-Content -LiteralPath 'data\api-owner.json'
 for($i=0;$i -lt 60;$i++){try{$existing=Invoke-RestMethod 'http://127.0.0.1:8765/api/health';break}catch{Start-Sleep -Milliseconds 250}}
 if(!$existing){throw '本地服务未启动，见data/api.stderr.log'}
}
if(!(Test-Path -LiteralPath 'dist\index.html')){throw '请先运行 npm run build'}
if(!$NoOpen){Start-Process 'http://127.0.0.1:8765'}
