# One-time project setup. Safe to re-run: it skips anything that already exists.
# Creates only project-local things under .local/ and .venv/.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'env.ps1')
Set-Location $script:Root

function New-Secret { -join ((48..57) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ }) }

# 1. Secrets in .env
$envFile = Join-Path $script:Root '.env'
if (-not (Test-Path $envFile)) {
    $platformPw = New-Secret; $shopPw = New-Secret
    $text = Get-Content (Join-Path $script:Root '.env.example') -Raw
    $text = $text -replace 'rootcause:CHANGE_ME', "rootcause:$platformPw"
    $text = $text -replace 'shop:CHANGE_ME', "shop:$shopPw"
    $text = $text -replace 'JWT_SECRET=CHANGE_ME', "JWT_SECRET=$(New-Secret)$(New-Secret)"
    $text = $text -replace 'ADMIN_PASSWORD=CHANGE_ME', "ADMIN_PASSWORD=$(New-Secret)"
    [IO.File]::WriteAllText($envFile, $text)
    Write-Host 'Created .env with generated secrets'
}
$vars = @{}
Get-Content $envFile | Where-Object { $_ -match '^[A-Z_]+=' } | ForEach-Object { $k, $v = $_ -split '=', 2; $vars[$k] = $v }

# 2. Python virtual environment
if (-not (Test-Path '.venv\Scripts\python.exe')) { py -3.12 -m venv .venv }

# 3. Two PostgreSQL instances on D:, using the installed PostgreSQL 17 binaries.
function Initialize-Pg($name, $port, $user, $password, $dbs) {
    $data = Join-Path $script:Root ".local\$name"
    if (Test-Path (Join-Path $data 'PG_VERSION')) { return }
    $pwFile = Join-Path $env:TEMP "$name.pw"
    [IO.File]::WriteAllText($pwFile, $password)
    & "$env:PGBIN\initdb.exe" -D $data -U $user --pwfile=$pwFile --auth=scram-sha-256 --encoding=UTF8 --locale=C | Out-Null
    Remove-Item $pwFile
    Add-Content (Join-Path $data 'postgresql.conf') @"

# RootCause Copilot: small footprint for an 8 GB laptop
listen_addresses = '127.0.0.1'
port = $port
shared_buffers = 32MB
max_connections = 30
"@
    & (Join-Path $PSScriptRoot 'pg.ps1') start $name
    $env:PGPASSWORD = $password
    foreach ($db in $dbs) { & "$env:PGBIN\createdb.exe" -h 127.0.0.1 -p $port -U $user $db }
    Remove-Item Env:\PGPASSWORD
    Write-Host "Initialised $name on port $port"
}
$platformPw = ([regex]'rootcause:([^@]+)@').Match($vars['DATABASE_URL']).Groups[1].Value
$shopPw = ([regex]'shop:([^@]+)@').Match($vars['SHOP_DB_URL']).Groups[1].Value
Initialize-Pg 'pgdata' 5433 'rootcause' $platformPw @('rootcause', 'rootcause_test')
Initialize-Pg 'pgdata-shop' 5434 'shop' $shopPw @('shop')
Write-Host 'Setup complete'
