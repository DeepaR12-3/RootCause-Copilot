# Deploys the sample app to a NEW Minikube profile named "rootcause": a Hyper-V VM with all of its data
# on D:, kept apart from Docker and from your existing profiles. Nothing here changes a system setting:
# the two paths below are set for this script's process only.
#
#   .\scripts\k8s-deploy.ps1 check    read-only: runs every safety check, starts and creates nothing
#   .\scripts\k8s-deploy.ps1 up | down | status
#
# "up" HAS NEVER BEEN RUN. There is deliberately no action that deletes anything.
param(
    [Parameter(Mandatory)][ValidateSet('check', 'up', 'down', 'status')][string]$Action,
    [string]$ProfileName = 'rootcause'
)
$ErrorActionPreference = 'Stop'

$AllowedProfile = 'rootcause'
$MinikubeHome = 'D:\RootCauseK8s\minikube'
$KubeConfig = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\.local\kube\config'))
$DefaultHome = Join-Path $env:USERPROFILE '.minikube'
$DefaultKubeConfig = Join-Path $env:USERPROFILE '.kube\config'
$MinFreeMemoryGB = 3
$MinFreeDiskGB = 20

function Test-SamePath([string]$A, [string]$B) {
    # A value that isn't a single valid path, such as a list of kubeconfigs, can't be the approved one.
    try { return [IO.Path]::GetFullPath($A).TrimEnd('\') -ieq [IO.Path]::GetFullPath($B).TrimEnd('\') }
    catch { return $false }
}

# Runs before anything else, for every action. A problem here stops the script before it writes or starts anything.
function Assert-Safe {
    if ($ProfileName -ne $AllowedProfile) { throw "Refusing profile '$ProfileName': only '$AllowedProfile' may be used" }
    if ($env:MINIKUBE_HOME -and -not (Test-SamePath $env:MINIKUBE_HOME $MinikubeHome)) { throw "Refusing MINIKUBE_HOME '$env:MINIKUBE_HOME': only $MinikubeHome may be used" }
    if ($env:KUBECONFIG -and -not (Test-SamePath $env:KUBECONFIG $KubeConfig)) { throw "Refusing KUBECONFIG '$env:KUBECONFIG': only $KubeConfig may be used" }
    if (Test-SamePath $MinikubeHome $DefaultHome) { throw "Refusing the default Minikube home, which holds your existing profiles" }
    if (Test-SamePath $KubeConfig $DefaultKubeConfig) { throw "Refusing the default kubeconfig" }
    if (-not $MinikubeHome.StartsWith('D:\') -or -not $KubeConfig.StartsWith('D:\')) { throw "Refusing to run: the Minikube home ($MinikubeHome) and kubeconfig ($KubeConfig) must both be on D:" }
    foreach ($folder in 'profiles', 'machines') {
        $found = Get-ChildItem (Join-Path $MinikubeHome ".minikube\$folder") -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne $AllowedProfile }
        if ($found) { throw "Refusing to run: $MinikubeHome holds other $folder ($($found.Name -join ', '))" }
    }
    if (Test-Path $KubeConfig) {
        $contexts = @(& kubectl --kubeconfig $KubeConfig config get-contexts -o name)
        if ($LASTEXITCODE -ne 0) { throw "Refusing to run: could not read $KubeConfig" }
        $other = @($contexts | Where-Object { $_ -ne $AllowedProfile })
        if ($other) { throw "Refusing to run: $KubeConfig holds other contexts ($($other -join ', '))" }
    }
}

# What must be true before a VM can be created. These read the system and change nothing.
function Get-Blockers {
    $blockers = @()
    try { Get-VMSwitch -Name 'Default Switch' -ErrorAction Stop | Out-Null }
    catch { $blockers += "Hyper-V is not usable from this account: $($_.Exception.Message)" }
    $freeMemory = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB
    if ($freeMemory -lt $MinFreeMemoryGB) { $blockers += "Only $([math]::Round($freeMemory, 1)) GB of memory is free; $MinFreeMemoryGB GB is needed" }
    $freeDisk = (Get-PSDrive D).Free / 1GB
    if ($freeDisk -lt $MinFreeDiskGB) { $blockers += "Only $([math]::Round($freeDisk, 1)) GB is free on D:; $MinFreeDiskGB GB is needed" }
    return $blockers
}

# The only two places that run minikube or kubectl, so neither can reach another profile or kubeconfig.
function Invoke-Minikube {
    & minikube -p $AllowedProfile @args
    if ($LASTEXITCODE -ne 0) { throw "minikube $($args -join ' ') failed with exit code $LASTEXITCODE" }
}

function Invoke-Kube {
    $input | & kubectl --kubeconfig $KubeConfig --context $AllowedProfile @args
    if ($LASTEXITCODE -ne 0) { throw "kubectl $($args -join ' ') failed with exit code $LASTEXITCODE" }
}

Assert-Safe
if ($Action -eq 'check') {
    Write-Host "Profile:       $AllowedProfile (driver: hyperv)"
    Write-Host "MINIKUBE_HOME: $MinikubeHome (exists: $(Test-Path $MinikubeHome))"
    Write-Host "KUBECONFIG:    $KubeConfig (exists: $(Test-Path $KubeConfig))"
    $blockers = @(Get-Blockers)
    foreach ($blocker in $blockers) { Write-Host "NOT READY: $blocker" }
    if ($blockers) { exit 1 }
    Write-Host 'Ready. Nothing was created or started.'
    exit 0
}

$env:MINIKUBE_HOME = $MinikubeHome
$env:KUBECONFIG = $KubeConfig
. (Join-Path $PSScriptRoot 'env.ps1')
Set-Location $script:Root

switch ($Action) {
    'up' {
        $blockers = @(Get-Blockers)
        if ($blockers) { throw "Not creating the cluster: $($blockers -join '; ')" }
        # env.ps1 points temp files at the project, whose path has a space.
        $env:TEMP = $env:TMP = 'D:\RootCauseK8s\temp'
        New-Item -ItemType Directory -Force $MinikubeHome, $env:TEMP, (Split-Path $KubeConfig) | Out-Null

        Invoke-Minikube start --driver=hyperv '--hyperv-virtual-switch=Default Switch' --cpus=2 --memory=2200 --disk-size=20g --kubernetes-version=v1.35.1 --addons=default-storageclass --wait=apiserver
        Assert-Safe

        foreach ($service in 'storefront', 'inventory', 'payment') {
            Invoke-Minikube image build -t "rootcause/${service}:1.0" -f infrastructure/docker/service.Dockerfile --build-opt "build-arg=SERVICE=$service" .
        }
        Invoke-Minikube image build -t 'rootcause/traffic:1.0' -f infrastructure/docker/traffic.Dockerfile .

        Invoke-Kube apply -f infrastructure/kubernetes/shop.yaml
        $existing = Invoke-Kube -n shop get secret shop-db-credentials --ignore-not-found -o name
        if (-not $existing) {
            $password = -join ((48..57) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ })
            Invoke-Kube -n shop create secret generic shop-db-credentials "--from-literal=password=$password" "--from-literal=url=postgresql://shop:$password@shop-db:5432/shop"
        }
        Invoke-Kube apply -f infrastructure/kubernetes/rbac.yaml
        Invoke-Kube apply -f infrastructure/kubernetes/observability.yaml
        Invoke-Kube -n observability create configmap grafana-dashboards --from-file=infrastructure/grafana/service-health.json --dry-run=client -o yaml | Invoke-Kube apply -f -
        Invoke-Kube -n shop rollout status deployment/payment --timeout=180s
        Write-Host "Deployed. Forward ports with: kubectl --kubeconfig `"$KubeConfig`" --context $AllowedProfile -n observability port-forward svc/prometheus 9090"
    }
    'down' { Invoke-Minikube stop }
    'status' { Invoke-Minikube status; Invoke-Kube get pods -A }
}
