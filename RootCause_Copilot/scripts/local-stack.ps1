# Start or stop the Docker-free runtime: shop database, supervisor, sample services, Prometheus.
#   .\scripts\local-stack.ps1 start|stop|status
param([Parameter(Mandatory)][ValidateSet('start', 'stop', 'status')][string]$Action)
. (Join-Path $PSScriptRoot 'env.ps1')
Set-Location $script:Root

$run = Join-Path $script:Root '.local\run'
$logs = Join-Path $script:Root '.local\logs'
$python = Join-Path $script:Root '.venv\Scripts\python.exe'
$promExe = Get-ChildItem (Join-Path $script:Root '.local\tools\prometheus') -Recurse -Filter prometheus.exe -ErrorAction SilentlyContinue | Select-Object -First 1

function Start-Tracked($name, $exe, $arguments, $env) {
    $pidFile = Join-Path $run "$name.pid"
    if ((Test-Path $pidFile) -and (Get-Process -Id (Get-Content $pidFile) -ErrorAction SilentlyContinue)) { Write-Host "$name already running"; return }
    $process = Start-Process -FilePath $exe -ArgumentList $arguments -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $logs "$name.out.log") -RedirectStandardError (Join-Path $logs "$name.err.log")
    Set-Content $pidFile $process.Id
    Write-Host "$name started (pid $($process.Id))"
}

function Stop-Tracked($name) {
    $pidFile = Join-Path $run "$name.pid"
    if (-not (Test-Path $pidFile)) { return }
    $id = Get-Content $pidFile
    if (Get-Process -Id $id -ErrorAction SilentlyContinue) { & taskkill.exe /PID $id /T /F | Out-Null; Write-Host "$name stopped" }
    Remove-Item $pidFile
}

$shopDbUrl = (Get-Content (Join-Path $script:Root '.env') | Where-Object { $_ -match '^SHOP_DB_URL=' }) -replace '^SHOP_DB_URL=', ''

switch ($Action) {
    'start' {
        & (Join-Path $PSScriptRoot 'pg.ps1') status pgdata-shop *> $null
        if ($LASTEXITCODE -ne 0) { & (Join-Path $PSScriptRoot 'pg.ps1') start pgdata-shop | Out-Null }
        $env:SHOP_DB_URL = $shopDbUrl
        $env:TRACE_FILE = Join-Path $script:Root '.local\traces\spans.jsonl'
        Start-Tracked 'supervisor' $python @('"sample-services\supervisor.py"')
        if ($promExe) {
            $data = Join-Path $script:Root '.local\prometheus-data'
            Start-Tracked 'prometheus' $promExe.FullName @(
                '--config.file="infrastructure\prometheus\prometheus.local.yml"',
                "--storage.tsdb.path=`"$data`"", '--storage.tsdb.retention.time=6h',
                '--web.listen-address=127.0.0.1:9090')
        } else { Write-Warning 'Prometheus not found. Run: python scripts\download_tools.py prometheus' }
    }
    'stop' {
        Stop-Tracked 'prometheus'
        Stop-Tracked 'supervisor'
        & (Join-Path $PSScriptRoot 'pg.ps1') stop pgdata-shop | Out-Null
    }
    'status' {
        foreach ($name in 'supervisor', 'prometheus') {
            $pidFile = Join-Path $run "$name.pid"
            $alive = (Test-Path $pidFile) -and (Get-Process -Id (Get-Content $pidFile) -ErrorAction SilentlyContinue)
            Write-Host "$name : $(if ($alive) { 'running' } else { 'stopped' })"
        }
    }
}
