# Start/stop a project PostgreSQL instance: .\scripts\pg.ps1 start|stop|status pgdata|pgdata-shop
param(
    [Parameter(Mandatory)][ValidateSet('start', 'stop', 'status')][string]$Action,
    [Parameter(Mandatory)][ValidateSet('pgdata', 'pgdata-shop')][string]$Name
)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$bin = 'C:\Program Files\PostgreSQL\17\bin'
$data = Join-Path $root ".local\$Name"
$log = Join-Path $root ".local\logs\$Name.log"
New-Item -ItemType Directory -Force -Path (Split-Path $log) | Out-Null

function Invoke-PgCtl([string]$arguments) {
    # Run detached from this shell's output pipes. The server inherits pipes from pg_ctl and keeps
    # them open, so a caller reading them (even "| Out-Null") would wait forever.
    $process = Start-Process -FilePath "$bin\pg_ctl.exe" -ArgumentList $arguments -PassThru -WindowStyle Hidden
    $process.WaitForExit()
    $global:LASTEXITCODE = $process.ExitCode
}

switch ($Action) {
    'start' { Invoke-PgCtl "-D `"$data`" -l `"$log`" -w -t 30 start" }
    'stop' { Invoke-PgCtl "-D `"$data`" -m fast -w -t 30 stop" }
    'status' { & "$bin\pg_ctl.exe" -D $data status }
}
