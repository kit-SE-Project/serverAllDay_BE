$taskRepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$taskToolRoot = Join-Path $taskRepoRoot '.local/windows-dev/tools'
$env:JAVA_HOME = Join-Path $taskToolRoot 'jdk'
$taskRuntimePaths = @(
    (Join-Path $taskRepoRoot '.local/windows-dev/python/Scripts'),
    (Join-Path $taskToolRoot 'node'),
    (Join-Path $taskToolRoot 'jdk/bin'),
    (Join-Path $taskToolRoot 'maven/bin'),
    (Join-Path $taskToolRoot 'postgres/bin')
)
$env:PATH = ($taskRuntimePaths -join ';') + ';' + $env:PATH
$env:PYTHONIOENCODING = 'utf-8'
Write-Output 'Project runtimes are available in this terminal. No database secrets were exported.'
