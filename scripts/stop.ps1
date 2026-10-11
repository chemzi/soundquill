$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$pidFile=Join-Path $projectRoot 'data\api.pid'
if(Test-Path -LiteralPath $pidFile){
 $apiProcessId=[int](Get-Content -LiteralPath $pidFile)
 $process=Get-Process -Id $apiProcessId -ErrorAction SilentlyContinue
 if($process -and $process.ProcessName -eq 'python'){
  $ownerFile=Join-Path $projectRoot 'data\api-owner.json'
  if(!(Test-Path -LiteralPath $ownerFile)){throw '缺少进程归属记录，未停止任何进程。'}
  $owner=Get-Content -LiteralPath $ownerFile -Raw | ConvertFrom-Json
  if($owner.pid -ne $apiProcessId -or $owner.startTimeTicks -ne $process.StartTime.ToUniversalTime().Ticks){throw '进程ID已被复用，未停止任何进程。'}
  # Cancel owned media/ASR workers before stopping their API parent.
  try{
   $session=Invoke-RestMethod -Method Post 'http://127.0.0.1:8765/api/session' -Headers @{Origin='http://127.0.0.1:8765';'X-SoundQuill-Bootstrap'='1'}
   $sessionHeaders=@{'X-SoundQuill-Session'=$session.capability}
   $active=@(Invoke-RestMethod 'http://127.0.0.1:8765/api/jobs' -Headers $sessionHeaders | Where-Object {$_.state -in @('queued','running','cancelling')})
   foreach($job in $active){Invoke-RestMethod -Method Post "http://127.0.0.1:8765/api/jobs/$($job.id)/cancel" -Headers $sessionHeaders | Out-Null}
   for($i=0;$i -lt 60 -and $active.Count -gt 0;$i++){
    Start-Sleep -Milliseconds 250
    $active=@(Invoke-RestMethod 'http://127.0.0.1:8765/api/jobs' -Headers $sessionHeaders | Where-Object {$_.state -in @('queued','running','cancelling')})
   }
   if($active.Count -gt 0){throw '仍有任务未停止，请等待取消完成后重试。'}
  }catch{throw "未能确认工作进程停止，保留服务：$_"}
  Stop-Process -Id $apiProcessId
  Remove-Item -LiteralPath $pidFile
  Remove-Item -LiteralPath $ownerFile
 }
}
