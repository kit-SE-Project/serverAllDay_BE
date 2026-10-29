param([string]$ConnectionFile = "", [string]$BackendUrl = "")
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path $PSScriptRoot -Parent
Set-Location $ProjectRoot
if (-not (Test-Path ".local/config.json")) {
    if (-not $ConnectionFile) { throw "Provide -ConnectionFile path to the private manager-connection.json" }
    py -3 scripts/local.py setup --connection-file $ConnectionFile
    if ($LASTEXITCODE -ne 0) { throw "Manager setup failed" }
}
if ($BackendUrl) {
    py -3 scripts/local.py setup --backend-url $BackendUrl
    if ($LASTEXITCODE -ne 0) { throw "Backend URL update failed" }
}
py -3 scripts/local.py start
if ($LASTEXITCODE -ne 0) { throw "Manager startup failed" }
py -3 scripts/local.py status
