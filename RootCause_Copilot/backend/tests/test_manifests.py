"""Static checks on the Kubernetes files. They need no cluster, and they don't prove a deployment works."""
import json
from pathlib import Path

import pytest
import yaml

K8S = Path(__file__).resolve().parents[2] / "infrastructure" / "kubernetes"


def documents(name: str) -> list[dict]:
    return [doc for doc in yaml.safe_load_all((K8S / name).read_text(encoding="utf-8")) if doc]


def deployments(name: str) -> list[dict]:
    return [doc for doc in documents(name) if doc["kind"] == "Deployment"]


def role(name: str) -> dict:
    return next(doc for doc in documents("rbac.yaml") if doc["kind"] == "Role" and doc["metadata"]["name"] == name)


@pytest.mark.parametrize("name", ["shop.yaml", "observability.yaml"])
def test_every_container_has_resource_requests_and_limits(name):
    for deployment in deployments(name):
        for container in deployment["spec"]["template"]["spec"]["containers"]:
            resources = container["resources"]
            assert {"cpu", "memory"} <= set(resources["limits"]) and {"cpu", "memory"} <= set(resources["requests"]), deployment["metadata"]["name"]


def test_every_long_running_service_has_probes():
    for deployment in deployments("shop.yaml"):
        if deployment["metadata"]["name"] == "traffic-generator":
            continue
        container = deployment["spec"]["template"]["spec"]["containers"][0]
        assert "readinessProbe" in container and "livenessProbe" in container, deployment["metadata"]["name"]


def test_total_memory_limits_fit_the_laptop_budget():
    def megabytes(value: str) -> int:
        return int(value.removesuffix("Mi"))

    total = sum(
        megabytes(c["resources"]["limits"]["memory"])
        for name in ("shop.yaml", "observability.yaml")
        for d in deployments(name)
        for c in d["spec"]["template"]["spec"]["containers"]
    )
    assert total <= 1600, f"{total} MiB of limits would not fit inside the planned 2.2 GB Minikube profile"


def test_app_services_run_as_non_root():
    for deployment in deployments("shop.yaml"):
        if deployment["metadata"]["name"] == "shop-db":
            continue
        security = deployment["spec"]["template"]["spec"]["containers"][0]["securityContext"]
        assert security["runAsNonRoot"] is True and security["allowPrivilegeEscalation"] is False


def test_no_secret_values_in_manifests():
    for path in K8S.glob("*.yaml"):
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if doc and doc.get("kind") == "Secret":
                assert path.name == "secrets.template.yaml"
                assert all("REPLACE_WITH" in value for value in doc["stringData"].values())


def test_investigator_is_read_only_and_cannot_read_secrets():
    rules = role("investigator-read-only")["rules"]
    for rule in rules:
        assert set(rule["verbs"]) <= {"get", "list", "watch"}
        assert "secrets" not in rule["resources"]


def test_remediator_is_limited_to_named_deployments():
    for rule in role("remediator-restricted")["rules"]:
        assert set(rule["verbs"]) <= {"get", "patch"}
        assert rule["resourceNames"], "must name specific deployments"
        assert set(rule["resources"]) <= {"deployments", "deployments/scale"}
    assert "shop-db" not in role("remediator-restricted")["rules"][1]["resourceNames"], "the database must not be scalable"


def test_no_identity_gets_wildcards_or_cluster_admin():
    for doc in documents("rbac.yaml"):
        for rule in doc.get("rules", []):
            for field in ("verbs", "resources", "apiGroups"):
                assert "*" not in rule.get(field, [])
        if doc["kind"] in ("RoleBinding", "ClusterRoleBinding"):
            assert doc["roleRef"]["name"] != "cluster-admin"


def test_cluster_wide_role_covers_only_node_listing():
    for doc in documents("rbac.yaml"):
        if doc["kind"] == "ClusterRole":
            for rule in doc["rules"]:
                assert set(rule["verbs"]) <= {"get", "list"} and set(rule["resources"]) <= {"nodes", "namespaces"}


def test_grafana_dashboard_is_valid_json_with_queries():
    path = K8S.parent / "grafana" / "service-health.json"
    panels = json.loads(path.read_text(encoding="utf-8"))["panels"]
    assert len(panels) >= 5 and all(panel["targets"] for panel in panels)
