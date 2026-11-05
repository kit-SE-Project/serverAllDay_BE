param([ValidateSet('setup-demo','build','start','status','stop')][string]$Command = 'status')
$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$taskPython = Join-Path $taskRoot '.local/windows-dev/python/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) { throw 'Create the project Python environment first.' }
& $taskPython -B (Join-Path $PSScriptRoot 'dev.py') $Command
if ($LASTEXITCODE -ne 0) { throw ('Development command failed: ' + $Command) }
