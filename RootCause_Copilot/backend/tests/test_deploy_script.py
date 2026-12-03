"""Safeguards in scripts/k8s-deploy.ps1. Only its read-only "check" action is ever run here: "up" shares
the same first step, which the static tests pin in place. These tests do not prove a deployment works."""
import os
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "k8s-deploy.ps1"
TEXT = SCRIPT.read_text(encoding="utf-8")
CODE = "\n".join(line for line in TEXT.splitlines() if not line.lstrip().startswith("#"))
MINIKUBE_HOME = r"D:\RootCauseK8s\minikube"
windows_only = pytest.mark.skipif(os.name != "nt", reason="needs Windows PowerShell")


def check(profile: str | None = None, **environment) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("MINIKUBE_HOME", "KUBECONFIG")}
    env.update(environment)
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "check"]
    return subprocess.run(command + (["-ProfileName", profile] if profile else []), env=env, capture_output=True, text=True, timeout=120)


def test_uses_hyper_v_and_the_approved_paths():
    assert "--driver=hyperv" in CODE and "--driver=docker" not in CODE
    assert f"$MinikubeHome = '{MINIKUBE_HOME}'" in CODE
    assert r"'..\.local\kube\config'" in CODE


def test_cannot_delete_anything():
    assert not re.search(r"\b(delete|purge|Remove-Item|rm)\b", CODE, re.IGNORECASE)


def test_changes_no_system_setting():
    assert not re.search(r"setx|SetEnvironmentVariable|Set-VM|Add-LocalGroupMember|Set-ItemProperty", CODE, re.IGNORECASE)
    assert "docker " not in CODE.lower().replace("infrastructure/docker", "")


def test_guard_runs_before_any_action_or_write():
    assert CODE.index("\nAssert-Safe\n") < min(CODE.index(marker) for marker in ("$env:MINIKUBE_HOME = $MinikubeHome", "env.ps1", "switch ($Action)", "New-Item"))


def test_up_rechecks_after_starting_and_refuses_when_not_ready():
    up = CODE[CODE.index("'up' {"):]
    assert up.index("Get-Blockers") < up.index("Invoke-Minikube start") < up.index("Assert-Safe")


def test_every_minikube_and_kubectl_call_is_pinned():
    direct = [line.strip() for line in CODE.splitlines() if re.search(r"&\s*(minikube|kubectl)\b", line)]
    assert direct == [
        "$contexts = @(& kubectl --kubeconfig $KubeConfig config get-contexts -o name)",
        "& minikube -p $AllowedProfile @args",
        "$input | & kubectl --kubeconfig $KubeConfig --context $AllowedProfile @args",
    ]
    assert "Invoke-Minikube" in CODE and not re.search(r"^\s*(minikube|kubectl)\s", CODE, re.MULTILINE)


@windows_only
@pytest.mark.parametrize("profile", ["minikube", "devops-multinode", "other"])
def test_refuses_any_other_profile(profile):
    done = check(profile)
    assert done.returncode != 0 and "Refusing profile" in done.stdout + done.stderr


@windows_only
def test_refuses_the_default_minikube_home():
    done = check(MINIKUBE_HOME=str(Path(os.environ["USERPROFILE"]) / ".minikube"))
    assert done.returncode != 0 and "Refusing MINIKUBE_HOME" in done.stdout + done.stderr


@windows_only
def test_refuses_the_default_kubeconfig():
    done = check(KUBECONFIG=str(Path(os.environ["USERPROFILE"]) / ".kube" / "config"))
    assert done.returncode != 0 and "Refusing KUBECONFIG" in done.stdout + done.stderr


@windows_only
def test_refuses_a_kubeconfig_list_that_includes_the_default():
    approved = SCRIPT.parents[1] / ".local" / "kube" / "config"
    done = check(KUBECONFIG=f"{approved};{Path(os.environ['USERPROFILE']) / '.kube' / 'config'}")
    assert done.returncode != 0 and "Refusing KUBECONFIG" in done.stdout + done.stderr


@windows_only
def test_check_accepts_the_approved_paths_and_creates_nothing():
    kube_folder = SCRIPT.parents[1] / ".local" / "kube"
    before = (Path(MINIKUBE_HOME).parent.exists(), kube_folder.exists())
    done = check(MINIKUBE_HOME=MINIKUBE_HOME, KUBECONFIG=str(kube_folder / "config"))
    output = done.stdout + done.stderr
    assert "Refusing" not in output and "Profile:" in output, output
    assert (Path(MINIKUBE_HOME).parent.exists(), kube_folder.exists()) == before
