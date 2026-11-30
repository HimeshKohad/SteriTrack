param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 55432
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$dataDir = Join-Path $repoRoot 'backend\.local-db'
$binDir = $env:POSTGRES_BIN
if (-not $binDir) {
    $initdbCommand = Get-Command initdb.exe -ErrorAction SilentlyContinue
    if ($initdbCommand) { $binDir = Split-Path -Parent $initdbCommand.Source }
}
if (-not $binDir) {
    throw 'PostgreSQL bin directory is not on PATH. Set POSTGRES_BIN to the directory containing initdb.exe and pg_ctl.exe.'
}

$initdb = Join-Path $binDir 'initdb.exe'
$pgCtl = Join-Path $binDir 'pg_ctl.exe'
$createdb = Join-Path $binDir 'createdb.exe'
$psql = Join-Path $binDir 'psql.exe'
foreach ($tool in @($initdb, $pgCtl, $createdb, $psql)) {
    if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) { throw "Required PostgreSQL tool not found: $tool" }
}

if (-not (Test-Path -LiteralPath (Join-Path $dataDir 'PG_VERSION') -PathType Leaf)) {
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    & $initdb -D $dataDir -U steritrack --auth-local=trust --auth-host=trust --no-locale --encoding=UTF8
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL cluster initialization failed.' }
}

& $pgCtl -D $dataDir status *> $null
if ($LASTEXITCODE -ne 0) {
    # Keep the open log outside PGDATA so Windows recovery can scan PGDATA.
    $logPath = Join-Path $repoRoot 'backend\local-db.log'
    & $pgCtl -D $dataDir -l $logPath -o "-h 127.0.0.1 -p $Port" -w start
    if ($LASTEXITCODE -ne 0) {
        Get-Content -LiteralPath $logPath -Tail 12 | Write-Host
        throw "PostgreSQL could not start on port $Port. See $logPath"
    }
}

$databaseExists = & $psql -h 127.0.0.1 -p $Port -U steritrack -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='steritrack';"
if ($LASTEXITCODE -ne 0) { throw 'Could not connect to the local PostgreSQL server.' }
if (@($databaseExists) -notcontains '1') {
    & $createdb -h 127.0.0.1 -p $Port -U steritrack steritrack
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the SteriTrack database.' }
}

Write-Host "SteriTrack local PostgreSQL is ready on 127.0.0.1:$Port."

