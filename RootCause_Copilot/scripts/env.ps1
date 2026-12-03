# Dot-source this in any terminal used for the project:  . .\scripts\env.ps1
# It redirects caches and temp files to D: for this terminal only.
# No system-wide setting is changed.
$script:Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$local = Join-Path $script:Root '.local'

foreach ($dir in 'pip-cache','npm-cache','huggingface','temp','logs','traces','tools','ollama-models','run') {
    New-Item -ItemType Directory -Force -Path (Join-Path $local $dir) | Out-Null
}

$env:PROJECT_ROOT      = $script:Root
$env:PIP_CACHE_DIR     = Join-Path $local 'pip-cache'
$env:npm_config_cache  = Join-Path $local 'npm-cache'
$env:HF_HOME           = Join-Path $local 'huggingface'
$env:TEMP              = Join-Path $local 'temp'
$env:TMP               = Join-Path $local 'temp'
$env:OLLAMA_MODELS     = Join-Path $local 'ollama-models'
$env:PYTHONUTF8        = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PGBIN             = 'C:\Program Files\PostgreSQL\17\bin'

$venvScripts = Join-Path $script:Root '.venv\Scripts'
$tools = Join-Path $local 'tools'
$env:PATH = "$venvScripts;$tools;$env:PATH"
