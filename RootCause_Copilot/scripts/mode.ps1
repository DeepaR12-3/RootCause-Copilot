# Switch runtime mode, so everything doesn't run at once on an 8 GB laptop.
#   build        databases only, for coding and tests
#   monitor      services, Prometheus and backend; no LLM (detection and fault lab)
#   investigate  monitor plus Ollama, for AI analysis; the model unloads after each request
#   stop         stop everything this project started
#   status       show what is running
param([Parameter(Mandatory)][ValidateSet('build', 'monitor', 'investigate', 'stop', 'status')][string]$Mode)
$here = $PSScriptRoot

function Show-Status {
    & "$here\local-stack.ps1" status
    & "$here\backend.ps1" status
    & "$here\ollama.ps1" status
    $os = Get-CimInstance Win32_OperatingSystem
    Write-Host ("Free RAM: {0:N1} GB" -f ($os.FreePhysicalMemory / 1MB))
}

switch ($Mode) {
    'build' {
        & "$here\ollama.ps1" stop
        & "$here\backend.ps1" stop
        & "$here\local-stack.ps1" stop
        & "$here\pg.ps1" start pgdata
    }
    'monitor' {
        & "$here\ollama.ps1" stop
        & "$here\local-stack.ps1" start
        & "$here\backend.ps1" start
    }
    'investigate' {
        & "$here\local-stack.ps1" start
        & "$here\backend.ps1" start
        & "$here\ollama.ps1" start
    }
    'stop' {
        & "$here\ollama.ps1" stop
        & "$here\backend.ps1" stop
        & "$here\local-stack.ps1" stop
        & "$here\pg.ps1" stop pgdata
    }
    'status' { Show-Status }
}
