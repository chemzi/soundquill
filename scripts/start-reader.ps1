param([string]$PythonPath='', [string]$DataDirectory='', [string]$RuntimeConfig='')
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
if(!$PythonPath -and (Test-Path -LiteralPath '.local-runtime.json')){
 $localSettings=Get-Content -LiteralPath '.local-runtime.json' -Raw | ConvertFrom-Json
 $PythonPath=$localSettings.api_python
}
if(!$PythonPath -or !(Test-Path -LiteralPath $PythonPath)){throw '请用 -PythonPath 指定现有听见 Python 环境；不会自动安装或更改环境。'}
if(!(Test-Path -LiteralPath 'dist/reader.html')){throw '缺少连续阅读构建，请先运行 npm run build。'}
# Never mistake another running build for this one or terminate its owner.
$probe=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,8765)
try{$probe.Start()}catch{throw '8765 端口已占用。请自行关闭旧听见/网页服务后重试；本脚本不会连接或停止旧服务。'}finally{$probe.Stop()}
if($DataDirectory){$env:SOUNDQUILL_DATA_DIR=[IO.Path]::GetFullPath($DataDirectory)}
if($RuntimeConfig){$env:SOUNDQUILL_CONFIG_PATH=[IO.Path]::GetFullPath($RuntimeConfig)}
$env:PYTHONPATH=$projectRoot+';'+(Join-Path $projectRoot '.runtime/site-packages')
$env:PYTHONDONTWRITEBYTECODE='1'
Write-Host '听见连续阅读：启动后打开 http://127.0.0.1:8765 。关闭此终端或 Ctrl+C 仅停止本次服务。'
Write-Host '已有项目保留在原数据目录；本次会话模型密钥仍需在应用中输入，不从其他程序提取。'
& $PythonPath -B -m uvicorn backend.app:app --host 127.0.0.1 --port 8765 --no-access-log
exit $LASTEXITCODE
