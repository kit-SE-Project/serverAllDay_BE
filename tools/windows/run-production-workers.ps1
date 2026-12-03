$ErrorActionPreference = 'Stop'
$backendRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$productionRoot = Join-Path $backendRoot '.local\windows-production'
$managerRoot = Join-Path $backendRoot 'windows-manager\server-allday-manager'
$python = Join-Path $backendRoot '.local\windows-dev\python\Scripts\python.exe'
# Keep the original mutex name to avoid a second supervisor during upgrades.
$guard = New-Object System.Threading.Mutex($false, 'Local\ServerAllDayProductionPve06Pve07')
if (-not $guard.WaitOne(0)) { exit 0 }
try {
    while ($true) {
        $processes = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'")
        foreach ($node in @('pve01','pve06','pve07')) {
            $config = if ($node -eq 'pve01') { Join-Path $managerRoot '.local\config.prod.json' } else { Join-Path $productionRoot ($node + '.json') }
            if (-not (Test-Path -LiteralPath $config)) { throw ('Missing production config: ' + $node) }
            $existing = @($processes | Where-Object {
                $_.CommandLine -like '*-m manager.server*' -and
                $_.CommandLine.Replace('/', '\').IndexOf($config, [StringComparison]::OrdinalIgnoreCase) -ge 0
            })
            if ($existing.Count -gt 0) { continue }
            $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
            $stdout = Join-Path $productionRoot ($node + '-' + $stamp + '.stdout.log')
            $stderr = Join-Path $productionRoot ($node + '-' + $stamp + '.stderr.log')
            $arguments = '-B -m manager.server --config "' + $config + '"'
            $child = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $managerRoot -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
            [pscustomobject]@{ node=$node; pid=$child.Id; startedAt=(Get-Date).ToString('o'); config=$config; stdout=$stdout; stderr=$stderr } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $productionRoot ($node + '.process.json')) -Encoding UTF8
        }
        Start-Sleep -Seconds 15
    }
}
finally {
    $guard.ReleaseMutex()
    $guard.Dispose()
}
