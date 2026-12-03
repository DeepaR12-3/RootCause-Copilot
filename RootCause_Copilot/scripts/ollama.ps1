# Portable Ollama, with models on D:. Nothing is installed or changed system-wide.
#   .\scripts\ollama.ps1 start | stop | status | pull <model>
param(
    [Parameter(Mandatory)][ValidateSet('start', 'stop', 'status', 'pull')][string]$Action,
    [string]$Model
)
. (Join-Path $PSScriptRoot 'env.ps1')
$exe = Join-Path $script:Root '.local\tools\ollama\ollama.exe'
$pidFile = Join-Path $script:Root '.local\run\ollama.pid'
$logs = Join-Path $script:Root '.local\logs'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_KEEP_ALIVE = '0'          # Free the memory as soon as a request finishes.
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'

function Test-Running { (Test-Path $pidFile) -and (Get-Process -Id (Get-Content $pidFile) -ErrorAction SilentlyContinue) }

switch ($Action) {
    'start' {
        if (Test-Running) { Write-Host 'ollama already running'; return }
        $process = Start-Process -FilePath $exe -ArgumentList 'serve' -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $logs 'ollama.out.log') -RedirectStandardError (Join-Path $logs 'ollama.err.log')
        Set-Content $pidFile $process.Id
        Write-Host "ollama started (pid $($process.Id)); models in $env:OLLAMA_MODELS"
    }
    'stop' {
        if (Test-Path $pidFile) {
            $id = Get-Content $pidFile
            if (Get-Process -Id $id -ErrorAction SilentlyContinue) { & taskkill.exe /PID $id /T /F | Out-Null; Write-Host 'ollama stopped' }
            Remove-Item $pidFile
        }
    }
    'status' { Write-Host "ollama : $(if (Test-Running) { 'running' } else { 'stopped' })"; if (Test-Running) { & $exe list } }
    'pull' { & $exe pull $Model }
}
