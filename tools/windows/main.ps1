param([ValidateSet('setup','start','start-backend','start-manager','start-frontend','status','stop','backup')][string]$Command = 'status')
$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$projectPython = Join-Path $projectRoot '.local/windows-dev/python/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $projectPython)) { throw 'Run tools/windows/setup_tools.py first.' }
& $projectPython -B (Join-Path $PSScriptRoot 'main.py') $Command
if ($LASTEXITCODE -ne 0) { throw "MAIN $Command failed (exit $LASTEXITCODE)." }
