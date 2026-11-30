$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$dataDir = Join-Path $repoRoot 'backend\.local-db'
$binDir = $env:POSTGRES_BIN
if (-not $binDir) {
    $pgCtlCommand = Get-Command pg_ctl.exe -ErrorAction SilentlyContinue
    if ($pgCtlCommand) { $binDir = Split-Path -Parent $pgCtlCommand.Source }
}
if (-not $binDir) {
    throw 'PostgreSQL bin directory is not on PATH. Set POSTGRES_BIN to the directory containing pg_ctl.exe.'
}

$pgCtl = Join-Path $binDir 'pg_ctl.exe'
if (-not (Test-Path -LiteralPath (Join-Path $dataDir 'PG_VERSION') -PathType Leaf)) {
    Write-Host 'No project-local PostgreSQL cluster exists.'
    exit 0
}

& $pgCtl -D $dataDir -m fast -w stop
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL did not stop cleanly.' }
Write-Host 'SteriTrack local PostgreSQL stopped.'

