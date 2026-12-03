# RootCause Copilot: Kubernetes Deployment Guide

This guide documents the Kubernetes deployment work contained in the repository. It is based strictly on the project scripts and manifests, and it is intentionally clear that no real cluster deployment has been performed.

Important:
- This project is primarily a local runtime demonstration.
- The Kubernetes deployment path is included in the repository, but not claimed as a verified real-cluster deployment.
- The deployment script deliberately protects against reusing the wrong profile or kubeconfig.
- The project does not start Docker, Minikube, or WSL2 in this workflow.

## 1. What the project includes

The repository includes:
- Kubernetes manifests in `infrastructure/kubernetes/`
- a deployment script at `scripts/k8s-deploy.ps1`
- RBAC and observability configuration
- a sample shop application namespace with storefront, inventory, payment, database, and traffic generation

The manifests define:
- `shop` namespace
- `observability` namespace
- Prometheus monitoring
- Jaeger tracing
- Grafana provisioning
- sample application deployments and services
- restricted RBAC identities for investigator, remediator, and faultlab roles

## 2. Deployment script and safety model

The deployment script is `scripts/k8s-deploy.ps1`.

The script enforces strict safety checks:
- only the profile name `rootcause` is permitted
- `MINIKUBE_HOME` must be `D:\RootCauseK8s\minikube`
- `KUBECONFIG` must be a project-local file under `.local\kube\config`
- default Minikube home and default kubeconfig are rejected
- Minikube home and kubeconfig must stay on drive D:
- only a dedicated profile is allowed; other profiles in the same Minikube home are rejected

The script also checks memory and disk before creating anything:
- minimum free memory: `3 GB`
- minimum free disk on D:: `20 GB`

This is a strong safety gate and a clear sign that the script is designed for a controlled, isolated environment rather than a broad cluster deployment.

## 3. Deployment commands in the repository

### Read-only safety check

```powershell
.\scripts\k8s-deploy.ps1 check
```

This is the safest command to run first. It checks the environment and exits before creating anything.

### Start the cluster and deploy the sample app

```powershell
.\scripts\k8s-deploy.ps1 up
```

This script does the following:
- checks the environment again
- sets `MINIKUBE_HOME` and `KUBECONFIG` for the script process
- starts a dedicated Minikube profile named `rootcause`
- builds the service images from Dockerfiles in `infrastructure/docker`
- applies the Kubernetes manifests from `infrastructure/kubernetes`
- creates a secret for the shop database credentials if it does not already exist
- applies RBAC and observability manifests
- rolls out the payment deployment
- outputs a port-forward example for Prometheus

### Stop the cluster

```powershell
.\scripts\k8s-deploy.ps1 down
```

### Show status

```powershell
.\scripts\k8s-deploy.ps1 status
```

## 4. Deployment prerequisites

The script itself identifies the required environment:
- Hyper-V must be usable on the current account
- a Minikube profile named `rootcause` is required
- the Minikube home is stored under `D:\RootCauseK8s\minikube`
- the kubeconfig is stored under `.local\kube\config`
- the deployer must have enough free memory and D: space

The script also uses a dedicated profile and a dedicated kubeconfig so that no existing local Minikube state is touched.

## 5. Manifest architecture

The manifests in `infrastructure/kubernetes/` define a small sample application and observability stack.

### shop namespace

`infrastructure/kubernetes/shop.yaml` defines:
- namespace `shop`
- config map `shop-config`
- Deployments for `storefront`, `inventory`, `payment`, `shop-db`, and `traffic-generator`
- Services for those workloads
- built-in health probes and resource limits

The sample app is intentionally sized for an 8 GB laptop and uses small resource requests and limits.

### RBAC separation

`infrastructure/kubernetes/rbac.yaml` defines separate service accounts and least-privilege roles:
- `rootcause-investigator` for read-only observation
- `rootcause-remediator` for limited deployment patching and scaling
- `rootcause-faultlab` for test-only fault injection rights

This is a clear model for controlled operations and not unrestricted cluster access.

### Observability stack

`infrastructure/kubernetes/observability.yaml` defines:
- namespace `observability`
- Prometheus discovery and configuration
- Jaeger all-in-one collector
- Grafana provisioning and dashboards

Prometheus is configured to discover pods by annotations and to scrape those pods.

## 6. Deployment flow on another suitable computer

A suitable computer would need to meet the script’s requirements before attempting the cluster path.

The validation sequence is:

1. confirm Hyper-V support is available
2. ensure the script’s dedicated Minikube profile and kubeconfig are acceptable
3. run:

```powershell
.\scripts\k8s-deploy.ps1 check
```

4. if it reports readiness, then:

```powershell
.\scripts\k8s-deploy.ps1 up
```

5. confirm status:

```powershell
.\scripts\k8s-deploy.ps1 status
```

6. inspect the deployed pods and services from the dedicated context

The script’s comments explicitly state:
- `up` has never been run in this project
- no destructive action is included
- the system is designed to protect local Minikube state and the default kubeconfig

## 7. Services and health checks

The Kubernetes manifests define readiness and liveness checks for the sample services.

Examples:
- `storefront`, `inventory`, and `payment` check `/ready` and `/health` on port `8080`
- `shop-db` uses `pg_isready`
- Prometheus uses `/-/ready` and `/-/healthy`
- Grafana uses `/api/health`

These checks confirm the sample environment is functional before the investigation logic treats it as healthy.

## 8. Cleanup

To stop the dedicated Minikube environment:

```powershell
.\scripts\k8s-deploy.ps1 down
```

The script is careful not to destroy arbitrary system state. It is explicitly constrained to a single profile and path.

## 9. What has and has not been verified

The repository contains a real Kubernetes deployment path and checked manifests, but the project documentation is explicit that:
- the Kubernetes code was tested using a fake API server, not a real cluster
- no real cluster deployment has been performed
- the direct Minikube script is not treated as validated here

This is the correct wording for the project state. The deployment guide documents the path, but does not claim live success beyond the code and script checks.

## 10. Common issues to look for

### Hyper-V or Minikube prerequisites are missing
The script checks for Hyper-V support and the minimum memory and disk thresholds. If a blocker exists, it stops before creating the cluster.

### Wrong profile or kubeconfig is in use
The script refuses to run if the environment is not exactly constrained to the `rootcause` profile and dedicated paths.

### Insufficient memory or disk
The script refuses to create the Minikube VM when free memory or drive space is below the required thresholds.

### Real deployment not tested
The project has not performed a live real-cluster deployment in the current workflow. Use the script and manifests as a controlled deployment template, not as proof of a complete successful real deployment.

## 11. Summary

The Kubernetes deployment in RootCause Copilot is a protected, small-environment deployment path for a dedicated Minikube profile on D:. It is designed to keep the workload separate from the user’s existing Minikube and kubeconfig state, and it is documented as a template for a suitable host, not as a verified real-cluster deployment.

The correct project stance is:
- manifests exist
- scripts exist
- safety checks exist
- real deployment remains unverified
- local runtime remains the primary verified path
