$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$PythonW = "C:\Users\hogri\AppData\Local\Python\pythoncore-3.12-64\pythonw.exe"
if (-not (Test-Path $PythonW)) { $PythonW = "pythonw.exe" }

$TaskName = "SARA_AGENT_Background"
$Action = New-ScheduledTaskAction -Execute $PythonW -Argument "-m uvicorn app.main:app --host 127.0.0.1 --port 8000" -WorkingDirectory $Root
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 0)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "Runs SARA AGENT persistent backend & reminder scheduler silently on login." -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Write-Host "Registered and started Windows background service '$TaskName'." -ForegroundColor Green
