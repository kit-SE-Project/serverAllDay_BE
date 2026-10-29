# Run on the Windows management PC only after initial setup and demo checks.
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path $PSScriptRoot -Parent
if (-not (Test-Path (Join-Path $ProjectRoot ".local/config.json"))) { throw "Complete setup first" }
$PythonLauncher = (Get-Command py.exe).Source
$Script = Join-Path $ProjectRoot "scripts/local.py"
$Action = New-ScheduledTaskAction -Execute $PythonLauncher -Argument "-3 `"$Script`" start" -WorkingDirectory $ProjectRoot
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)
$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "ServerAlldayManager" -Action $Action -Trigger $Trigger -Settings $Settings -Principal $Principal -Force | Out-Null
Write-Output "Created ServerAlldayManager: starts when this Windows user signs in."
