# Start or stop the backend (FastAPI on port 8000): .\scripts\backend.ps1 start|stop|status
param([Parameter(Mandatory)][ValidateSet('start', 'stop', 'status')][string]$Action)
. (Join-Path $PSScriptRoot 'env.ps1')
Set-Location $script:Root
$pidFile = Join-Path $script:Root '.local\run\backend.pid'
$logs = Join-Path $script:Root '.local\logs'
switch ($Action) {
    'start' {
        if ((Test-Path $pidFile) -and (Get-Process -Id (Get-Content $pidFile) -ErrorAction SilentlyContinue)) { Write-Host 'backend already running'; return }
        & (Join-Path $PSScriptRoot 'pg.ps1') status pgdata *> $null
        if ($LASTEXITCODE -ne 0) { & (Join-Path $PSScriptRoot 'pg.ps1') start pgdata | Out-Null }
        & (Join-Path $script:Root '.venv\Scripts\alembic.exe') -c backend\alembic.ini upgrade head
        # Start-Process overwrites its log files, so keep the previous run's log.
        $archive = Join-Path $logs 'archive'
        New-Item -ItemType Directory -Force $archive | Out-Null
        $previous = Join-Path $logs 'backend.out.log'
        if ((Test-Path $previous) -and (Get-Item $previous).Length -gt 0) { Move-Item $previous (Join-Path $archive "backend-$(Get-Date -Format yyyyMMdd-HHmmss).log") }
        $process = Start-Process -FilePath (Join-Path $script:Root '.venv\Scripts\python.exe') `
            -ArgumentList '-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', '8000', '--log-level', 'warning', '--no-access-log' `
            -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'backend.out.log') -RedirectStandardError (Join-Path $logs 'backend.err.log')
        Set-Content $pidFile $process.Id
        Write-Host "backend started (pid $($process.Id)) on http://127.0.0.1:8000"
    }
    'stop' {
        if (Test-Path $pidFile) {
            $id = Get-Content $pidFile
            if (Get-Process -Id $id -ErrorAction SilentlyContinue) { & taskkill.exe /PID $id /T /F | Out-Null; Write-Host 'backend stopped' }
            Remove-Item $pidFile
        }
    }
    'status' {
        $alive = (Test-Path $pidFile) -and (Get-Process -Id (Get-Content $pidFile) -ErrorAction SilentlyContinue)
        Write-Host "backend : $(if ($alive) { 'running' } else { 'stopped' })"
    }
}
