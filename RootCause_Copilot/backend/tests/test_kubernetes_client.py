"""The Kubernetes code on the real kubernetes client, with only the HTTP layer replaced.

Requests go through the real serialisation, REST and response-parsing code to a strict fake API server.
It loads the real Deployments from shop.yaml, enforces the real permissions from rbac.yaml, requires a
timeout on every call, and returns 404 for anything it doesn't know.

These tests imitate an API server. They do NOT prove behaviour against a real cluster.
"""
import copy
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

import pytest
import urllib3
import yaml
from app.collectors import registry
from app.collectors.evidence import EvidenceCollector, interesting_log_lines
from app.collectors.kubernetes_runtime import FAULT_SERVICES, KubernetesControl, KubernetesGateway, WrongClusterError
from app.collectors.local_runtime import LocalGateway
from app.core.responses import UpstreamUnavailable
from app.detection.engine import Thresholds, evaluate
from app.diagnosis.rules import run_rules
from app.models import FaultInjectionRun, Incident
from app.services import faultlab
from app.services.faultlab import SCENARIOS, FaultLab
from kubernetes import client

pytestmark = pytest.mark.requires_db

K8S = Path(__file__).resolve().parents[2] / "infrastructure" / "kubernetes"
NOW = datetime(2026, 11, 1, 10, 0, 30, tzinfo=UTC)
EXITED = "2026-11-01T10:00:00Z"
INVESTIGATOR, REMEDIATOR, FAULTLAB = "rootcause-investigator", "rootcause-remediator", "rootcause-faultlab"


def _load(name: str) -> list[dict]:
    return [doc for doc in yaml.safe_load_all((K8S / name).read_text(encoding="utf-8")) if doc]


def _rules_for(identity: str) -> list[tuple[dict, bool]]:
    """(rule, cluster-wide?) for every role bound to this service account in rbac.yaml."""
    documents = _load("rbac.yaml")
    roles = {(d["kind"], d["metadata"]["name"]): d for d in documents if d["kind"] in ("Role", "ClusterRole")}
    result = []
    for binding in documents:
        if binding["kind"] in ("RoleBinding", "ClusterRoleBinding") and any(s["name"] == identity for s in binding["subjects"]):
            cluster_wide = binding["roleRef"]["kind"] == "ClusterRole"
            result += [(rule, cluster_wide) for rule in roles[(binding["roleRef"]["kind"], binding["roleRef"]["name"])]["rules"]]
    return result


def _allowed(identity: str, group: str, resource: str, verb: str, name: str | None, namespace: str | None) -> bool:
    for rule, cluster_wide in _rules_for(identity):
        if namespace not in ("shop", None) and not cluster_wide:
            continue
        if namespace is None and not cluster_wide:
            continue
        if group in rule["apiGroups"] and resource in rule["resources"] and verb in rule["verbs"]:
            names = rule.get("resourceNames")
            # A list can't be limited by name, so a rule with names never allows one.
            if not names or (name in names and verb != "list"):
                return True
    return False


def _strategic_merge(target, patch):
    """How the API server merges these fields: dicts by key, and containers and env by their name."""
    if isinstance(patch, dict):
        return {**target, **{k: _strategic_merge(target.get(k), v) if k in target else v for k, v in patch.items()}}
    if isinstance(patch, list) and patch and all(isinstance(i, dict) and "name" in i for i in patch):
        merged = {i["name"]: i for i in target or []}
        for item in patch:
            merged[item["name"]] = _strategic_merge(merged.get(item["name"], {}), item)
        return list(merged.values())
    return patch


def container_status(name="app", ready=True, restarts=0, state=None, last_state=None):
    return {"name": name, "image": "x", "imageID": "", "ready": ready, "restartCount": restarts, "state": state or {"running": {"startedAt": EXITED}}, "lastState": last_state or {}}


def make_pod(name, service, phase="Running", statuses=None, deleting=False):
    status = {"phase": phase, "startTime": EXITED}
    if statuses is not None:
        status["containerStatuses"] = statuses
    metadata = {"name": name, "namespace": "shop", "labels": {"app": service}}
    if deleting:
        metadata["deletionTimestamp"] = EXITED
    return {"apiVersion": "v1", "kind": "Pod", "metadata": metadata, "spec": {"nodeName": "rootcause", "containers": [{"name": "app", "image": "x"}]}, "status": status}


def make_event(name, kind, reason="BackOff", message="m", **times):
    return {"metadata": {"name": f"e-{name}", "namespace": "shop"}, "involvedObject": {"kind": kind, "name": name}, "type": "Warning", "reason": reason, "message": message, **times}


def status_body(code, reason, message=""):
    return {"kind": "Status", "apiVersion": "v1", "status": "Failure", "reason": reason, "message": message, "code": code}


class Reply:
    def __init__(self, status, payload, reason="OK"):
        self.status, self.reason = status, reason
        self.data = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()

    def getheaders(self):
        return {"content-type": "application/json"}

    def getheader(self, name, default=None):
        return self.getheaders().get(name.lower(), default)


class FakeApiServer:
    def __init__(self):
        self.deployments = {d["metadata"]["name"]: copy.deepcopy(d) for d in _load("shop.yaml") if d["kind"] == "Deployment"}
        for item in self.deployments.values():
            item["status"] = {"replicas": 1, "readyReplicas": 1}
        self.pods = [make_pod(f"{name}-5f9-abc", name, statuses=[container_status()]) for name in self.deployments]
        self.events: list[dict] = []
        self.nodes = [{"metadata": {"name": "rootcause"}, "status": {"conditions": [{"type": "Ready", "status": "True"}], "nodeInfo": {"kubeletVersion": "v1.35.1", "architecture": "", "bootID": "", "containerRuntimeVersion": "", "kernelVersion": "", "kubeProxyVersion": "", "machineID": "", "operatingSystem": "", "osImage": "", "systemUUID": ""}}}]
        self.logs: dict[tuple[str, bool], str] = {}
        self.faults: dict[str, dict] = {}
        self.requests: list[tuple[str, str]] = []
        self.fail: dict[str, int] = {}  # Part of a path, and the status to answer with.
        self.down = False

    def handle(self, identity, method, url, **kw):
        path = urlsplit(url).path
        self.requests.append((method, path))
        assert kw.get("timeout") is not None, f"{method} {path} was sent with no timeout"
        if self.down:
            raise urllib3.exceptions.MaxRetryError(None, path, "connection refused")
        route = self._route(method, path)
        if route is None:
            return Reply(404, status_body(404, "NotFound", path), "Not Found")
        group, resource, verb, name, namespace, handler = route
        if not _allowed(identity, group, resource, verb, name, namespace):
            return Reply(403, status_body(403, "Forbidden", f"{identity} cannot {verb} {resource} {name}"), "Forbidden")
        for part, status in self.fail.items():
            if part in path:
                return Reply(status, status_body(status, "Injected"), "Injected")
        return handler(name, kw, dict(kw.get("fields") or []))

    def _route(self, method, path):
        path = unquote(path)
        read = {"GET": "get", "PATCH": "patch", "DELETE": "delete", "POST": "create"}.get(method)
        if path == "/api/v1/nodes":
            return "", "nodes", "list", None, None, lambda *_: Reply(200, {"apiVersion": "v1", "kind": "NodeList", "items": self.nodes})
        if path == "/api/v1/namespaces":
            return "", "namespaces", "list", None, None, lambda *_: Reply(200, {"apiVersion": "v1", "kind": "NamespaceList", "items": [{"metadata": {"name": "shop"}}]})
        match = re.fullmatch(r"/api/v1/namespaces/([^/]+)/(pods|events)", path)
        if match:
            handler = self._list_pods if match[2] == "pods" else (lambda *_: Reply(200, {"apiVersion": "v1", "kind": "EventList", "items": self.events}))
            return "", match[2], "list", None, match[1], handler
        match = re.fullmatch(r"/api/v1/namespaces/([^/]+)/pods/([^/]+)/log", path)
        if match:
            return "", "pods/log", "get", match[2], match[1], self._log
        match = re.fullmatch(r"/api/v1/namespaces/([^/]+)/pods/([^/]+)", path)
        if match:
            return "", "pods", read, match[2], match[1], self._delete_pod
        match = re.fullmatch(r"/api/v1/namespaces/([^/]+)/services/([^/]+)/proxy/__fault", path)
        if match:
            return "", "services/proxy", read, match[2], match[1], lambda name, kw, _: self._fault(method, name, kw)
        match = re.fullmatch(r"/apis/apps/v1/namespaces/([^/]+)/deployments", path)
        if match:
            return "apps", "deployments", "list", None, match[1], lambda *_: Reply(200, {"apiVersion": "apps/v1", "kind": "DeploymentList", "items": list(self.deployments.values())})
        match = re.fullmatch(r"/apis/apps/v1/namespaces/([^/]+)/deployments/([^/]+)(/scale)?", path)
        if match and match[2] in self.deployments:
            if match[3]:
                return "apps", "deployments/scale", read, match[2], match[1], self._scale
            return "apps", "deployments", read, match[2], match[1], lambda name, kw, _: self._deployment(method, name, kw)
        return None

    def _list_pods(self, _name, _kw, query):
        selector = query.get("labelSelector")
        wanted = selector.split("=")[1] if selector else None
        items = [p for p in self.pods if wanted in (None, p["metadata"]["labels"]["app"])]
        return Reply(200, {"apiVersion": "v1", "kind": "PodList", "items": items})

    def _log(self, name, _kw, query):
        previous = str(query.get("previous", "False")) == "True"
        if (name, previous) not in self.logs:
            return Reply(400, status_body(400, "BadRequest", "previous terminated container not found"), "Bad Request")
        return Reply(200, self.logs[(name, previous)])

    def _delete_pod(self, name, _kw, _query):
        self.pods = [p for p in self.pods if p["metadata"]["name"] != name]
        return Reply(200, {"apiVersion": "v1", "kind": "Status", "status": "Success"})

    @staticmethod
    def _require_merge_patch(kw):
        assert kw["headers"]["Content-Type"] == "application/strategic-merge-patch+json", kw["headers"]["Content-Type"]
        return json.loads(kw["body"])

    def _deployment(self, method, name, kw):
        if method == "PATCH":
            patch = self._require_merge_patch(kw)
            self.deployments[name] = _strategic_merge(self.deployments[name], patch)
            if "rootcause/restartedAt" in json.dumps(patch):
                self.faults.pop(name, None)  # New pods start with no fault state, as real ones do.
        return Reply(200, self.deployments[name])

    def _scale(self, name, kw, _query):
        replicas = self._require_merge_patch(kw)["spec"]["replicas"]
        self.deployments[name]["spec"]["replicas"] = replicas
        if replicas == 0:
            self.pods = [p for p in self.pods if p["metadata"]["labels"]["app"] != name]
        return Reply(200, {"apiVersion": "autoscaling/v1", "kind": "Scale", "metadata": {"name": name}, "spec": {"replicas": replicas}, "status": {"replicas": replicas}})

    def _fault(self, method, name, kw):
        service = name.split(":")[0]
        # A Service forwards only to ready pods, so this reflects a fault that blocks its own removal.
        if self.faults.get(service, {}).get("ready_fail"):
            return Reply(503, status_body(503, "ServiceUnavailable", f'no endpoints available for service "{name}"'), "Service Unavailable")
        if method == "POST":
            assert kw["headers"]["Content-Type"] == "application/json"
            self.faults[service] = json.loads(kw["body"])
        else:
            self.faults.pop(service, None)
        return Reply(200, {"ok": True})

    def patched_template(self, name) -> dict:
        return self.deployments[name]["spec"]["template"]

    def connection(self, identity):
        return SimpleNamespace(request=lambda method, url, **kw: self.handle(identity, method, url, **kw))


def _apis(server, identity):
    configuration = client.Configuration()
    configuration.host = "http://fake"
    api = client.ApiClient(configuration)
    api.rest_client.pool_manager = server.connection(identity)
    return client.CoreV1Api(api), client.AppsV1Api(api)


def reader(server) -> KubernetesGateway:
    core, apps = _apis(server, INVESTIGATOR)
    return KubernetesGateway("rootcause", "", "shop", core=core, apps=apps)


def writer(server, identity=FAULTLAB) -> KubernetesControl:
    core, apps = _apis(server, identity)
    return KubernetesControl("rootcause", "", "shop", core=core, apps=apps)


@pytest.fixture
def server():
    return FakeApiServer()


def _mapped(server, pod) -> object:
    server.pods = [pod]
    return next(p for p in reader(server).pods() if p.name == pod["metadata"]["name"])


# --- Reading with the investigator identity ---


def test_investigator_can_make_every_read_it_needs(server):
    gateway = reader(server)
    server.logs[("payment-5f9-abc", False)] = "a\nb"
    assert gateway.is_available()
    assert gateway.nodes()[0].kubelet_version == "v1.35.1"
    assert gateway.namespaces() == ["shop"]
    assert len(gateway.pods()) == len(server.deployments)
    assert {d.name for d in gateway.deployments()} == set(server.deployments)
    assert gateway.events() == []
    assert gateway.logs("payment") == "a\nb"


def test_crash_loop_and_previous_oom_kill_map_through_the_real_client(server):
    status = container_status(ready=False, restarts=3, state={"waiting": {"reason": "CrashLoopBackOff"}}, last_state={"terminated": {"exitCode": 137, "reason": "OOMKilled", "startedAt": EXITED, "finishedAt": EXITED}})
    pod = _mapped(server, make_pod("payment-5f9-abc", "payment", statuses=[status]))
    assert (pod.service, pod.status, pod.ready, pod.restart_count) == ("payment", "CrashLoopBackOff", False, 3)
    assert pod.last_exit["reason"] == "OOMKilled" and pod.last_exit["finished_at"] == "2026-11-01T10:00:00+00:00"


def test_container_that_has_just_exited_is_reported_as_exited(server):
    status = container_status(ready=False, state={"terminated": {"exitCode": 1, "reason": "Error", "startedAt": EXITED, "finishedAt": EXITED}})
    pod = _mapped(server, make_pod("inventory-5f9-abc", "inventory", statuses=[status]))
    assert pod.status == "Error" and pod.last_exit["exit_code"] == 1
    signals = evaluate([pod], [], [], {}, {}, Thresholds(), NOW)
    assert "readiness_failure" not in {s.type for s in signals}, "an exited container is not a readiness problem"


def test_current_exit_is_preferred_over_an_older_one(server):
    older = {"terminated": {"exitCode": 137, "reason": "OOMKilled", "startedAt": EXITED, "finishedAt": EXITED}}
    current = {"terminated": {"exitCode": 1, "reason": "Error", "startedAt": EXITED, "finishedAt": EXITED}}
    pod = _mapped(server, make_pod("inventory-5f9-abc", "inventory", statuses=[container_status(ready=False, state=current, last_state=older)]))
    assert pod.last_exit["exit_code"] == 1


def test_just_exited_oom_kill_still_raises_the_signal(server):
    status = container_status(ready=False, state={"terminated": {"exitCode": 137, "reason": "OOMKilled", "startedAt": EXITED, "finishedAt": EXITED}})
    pod = _mapped(server, make_pod("inventory-5f9-abc", "inventory", statuses=[status]))
    assert "oom_killed" in {s.type for s in evaluate([pod], [], [], {}, {}, Thresholds(), NOW)}


def test_pod_being_deleted_is_reported_as_terminating(server):
    pod = _mapped(server, make_pod("payment-5f9-abc", "payment", statuses=[container_status(ready=False)], deleting=True))
    assert pod.status == "Terminating"
    assert "readiness_failure" not in {s.type for s in evaluate([pod], [], [], {}, {}, Thresholds(), NOW)}


def test_pending_pod_without_container_status_maps_cleanly(server):
    pod = _mapped(server, make_pod("payment-5f9-abc", "payment", phase="Pending"))
    assert pod.status == "Pending" and not pod.ready and pod.restart_count == 0


def test_stopped_database_is_visible_to_detection_and_diagnosis(server, db, metrics, traces):
    writer(server).stop_database()
    gateway = reader(server)
    pods = gateway.pods()
    stopped = next(p for p in pods if p.service == "shop-db")
    assert (stopped.status, stopped.ready, stopped.name) == ("ScaledToZero", False, "shop-db")
    assert "service_unavailable" in {s.type for s in evaluate(pods, [], [], {}, {}, Thresholds(), NOW)}

    now = datetime.now(UTC)
    incident = Incident(service_name="shop-db", type="service_unavailable", title="Service unavailable on shop-db", severity="critical", affected_services=["shop-db"], signals=[], detected_at=now, last_seen_at=now)
    db.add(incident)
    db.flush()
    candidates = run_rules(EvidenceCollector(gateway, metrics, traces).collect(db, incident), now)
    assert candidates[0].cause == "db_unavailable" and candidates[0].decisive


def test_scale_to_zero_entry_appears_only_for_a_deployment_at_zero(server):
    assert "ScaledToZero" not in {p.status for p in reader(server).pods()}
    server.deployments["payment"]["spec"]["replicas"] = 0  # Pods still shutting down report themselves.
    assert "ScaledToZero" not in {p.status for p in reader(server).pods()}
    server.pods = [p for p in server.pods if p["metadata"]["labels"]["app"] != "payment"]
    assert [p.name for p in reader(server).pods() if p.status == "ScaledToZero"] == ["payment"]


def test_starting_the_database_again_removes_the_entry(server):
    control = writer(server)
    control.stop_database()
    control.start_database()
    server.pods.append(make_pod("shop-db-7c8-def", "shop-db", statuses=[container_status()]))
    assert next(p for p in reader(server).pods() if p.service == "shop-db").status == "Running"


def test_node_with_no_status_does_not_break_the_listing(server):
    server.nodes = [{"metadata": {"name": "bare"}}, {"metadata": {"name": "partial"}, "status": {"conditions": None}}]
    assert [(n.name, n.ready, n.kubelet_version) for n in reader(server).nodes()] == [("bare", False, None), ("partial", False, None)]


@pytest.mark.parametrize(
    ("name", "kind", "service"),
    [("payment-5f9-abc", "Pod", "payment"), ("shop-db-5f9-abc", "Pod", "shop-db"), ("payment-5f9", "ReplicaSet", "payment"), ("traffic-generator-5f9", "ReplicaSet", "traffic-generator"), ("shop-db", "Deployment", "shop-db")],
)
def test_events_map_back_to_the_service(server, name, kind, service):
    server.events = [make_event(name, kind, lastTimestamp=EXITED)]
    assert reader(server).events()[0].service == service


def test_events_use_any_timestamp_they_have_and_tolerate_none(server):
    server.events = [make_event("a-1-2", "Pod", eventTime="2026-11-01T10:00:01.000000Z", reportingComponent="x", reportingInstance="y", action="z"), make_event("b-1-2", "Pod"), make_event("c-1-2", "Pod", lastTimestamp=EXITED)]
    events = reader(server).events()
    assert [e.service for e in events] == ["b", "c", "a"] and events[0].time == ""


def test_failed_scheduling_event_reaches_detection(server):
    server.events = [make_event("payment-5f9-abc", "Pod", "FailedScheduling", "no nodes", lastTimestamp=EXITED)]
    assert "scheduling_failure" in {s.type for s in evaluate([], [], reader(server).events(), {}, {}, Thresholds(), NOW)}


def test_stalled_rollout_reaches_detection(server):
    server.deployments["payment"]["status"]["conditions"] = [{"type": "Progressing", "status": "False", "reason": "ProgressDeadlineExceeded", "message": "stuck"}]
    deployments = reader(server).deployments()
    assert "rollout_failure" in {s.type for s in evaluate([], deployments, [], {}, {}, Thresholds(), NOW)}


def test_a_single_json_log_line_is_returned_unchanged(server):
    """The client parses text as JSON first, which would rewrite this line with single quotes."""
    line = json.dumps({"ts": (datetime.now(UTC) - timedelta(seconds=5)).isoformat(), "level": "ERROR", "message": "boom"})
    server.logs[("payment-5f9-abc", False)] = line + "\n"
    text = reader(server).logs("payment")
    assert text == line
    assert interesting_log_lines(text) == [line]


def test_logs_come_from_every_pod_of_the_service(server):
    server.pods.append(make_pod("payment-5f9-def", "payment", statuses=[container_status()]))
    server.logs[("payment-5f9-abc", False)] = "from first\n"
    server.logs[("payment-5f9-def", False)] = "from second\n"
    assert reader(server).logs("payment") == "from first\nfrom second"


def test_missing_previous_container_gives_no_logs_and_does_not_hide_other_pods(server):
    server.pods.append(make_pod("payment-5f9-def", "payment", statuses=[container_status()]))
    server.logs[("payment-5f9-def", True)] = "crashed\n"
    assert reader(server).logs("payment", previous=True) == "crashed"


def test_logs_for_a_service_with_no_pods_are_empty(server):
    assert reader(server).logs("no-such-service") == ""


@pytest.mark.parametrize("status", [403, 404, 500, 503])
@pytest.mark.parametrize("read", ["pods", "deployments", "events", "nodes", "namespaces"])
def test_api_errors_become_the_one_known_failure(server, status, read):
    server.fail["/"] = status
    with pytest.raises(UpstreamUnavailable, match=str(status)):
        getattr(reader(server), read)()


def test_log_read_failure_other_than_a_missing_container_is_reported(server):
    server.fail["/log"] = 403
    with pytest.raises(UpstreamUnavailable, match="403"):
        reader(server).logs("payment")


def test_refused_connection_is_reported_and_availability_goes_false(server):
    server.down = True
    gateway = reader(server)
    assert gateway.is_available() is False
    with pytest.raises(UpstreamUnavailable):
        gateway.pods()


def test_detection_poll_survives_an_unreachable_cluster(server, db, metrics, traces):
    from app.detection.worker import Detector

    server.down = True
    assert Detector(reader(server), metrics, traces).poll(db) == []


# --- Writing with the fault-lab identity ---


def test_set_fault_reaches_the_service_with_a_json_body(server):
    writer(server).set_fault("payment", {"http_500_ratio": 0.7})
    assert server.faults == {"payment": {"http_500_ratio": 0.7}}
    assert ("POST", "/api/v1/namespaces/shop/services/payment%3A8080/proxy/__fault") in server.requests


def test_clear_fault_removes_it_without_restarting(server):
    control = writer(server)
    control.set_fault("payment", {"http_500_ratio": 0.7})
    before = copy.deepcopy(server.deployments)
    assert control.clear_fault("payment") == {"ok": True}
    assert server.faults == {} and server.deployments == before


@pytest.mark.parametrize("scenario", [s for s in SCENARIOS.values() if s.id != "control_host_load"], ids=lambda s: s.id)
def test_every_scenario_can_inject_and_clear_with_fault_lab_permissions(server, scenario):
    control = writer(server)
    scenario.inject(control)
    scenario.clear(control)


def test_all_six_fault_switch_scenarios_really_set_a_fault(server):
    switches = {"cpu_pressure", "memory_pressure", "network_latency", "packet_loss", "http_500", "readiness_failure"}
    for name in switches:
        server.faults.clear()
        SCENARIOS[name].inject(writer(server))
        assert server.faults, name


def test_host_load_scenario_reports_that_it_is_local_only(server):
    with pytest.raises(UpstreamUnavailable, match="local runtime"):
        SCENARIOS["control_host_load"].inject(writer(server))


def test_readiness_fault_is_cleared_by_restarting_only_its_own_deployment(server):
    control = writer(server)
    control.set_fault("inventory", {"ready_fail": True})
    before = copy.deepcopy(server.deployments)
    assert control.clear_fault("inventory") == {"ok": True, "cleared_by": "restart"}
    assert server.faults == {}
    annotations = server.patched_template("inventory")["metadata"]["annotations"]
    assert "rootcause/restartedAt" in annotations and annotations["prometheus.io/scrape"] == "true"
    assert server.patched_template("inventory")["spec"] == before["inventory"]["spec"]["template"]["spec"], "only the annotation may change"
    for name in set(server.deployments) - {"inventory"}:
        assert server.deployments[name] == before[name], f"{name} must not be touched"


@pytest.mark.parametrize("service", ["shop-db", "traffic-generator", "kube-system", "payment; rm -rf /", ""])
def test_no_fault_operation_can_reach_anything_but_the_sample_services(server, service):
    control = writer(server)
    server.fail["/proxy/"] = 503
    with pytest.raises(UpstreamUnavailable, match="no fault switch"):
        control.clear_fault(service)
    with pytest.raises(UpstreamUnavailable, match="no fault switch"):
        control.set_fault(service, {"ready_fail": True})
    assert server.requests == [], "must be refused before any request is sent"


def test_only_the_three_sample_services_have_a_fault_switch():
    assert FAULT_SERVICES == {"storefront", "inventory", "payment"}


@pytest.mark.parametrize("status", [400, 403, 404, 500])
def test_only_a_503_falls_back_to_a_restart(server, status):
    server.fail["/proxy/"] = status
    before = copy.deepcopy(server.deployments)
    with pytest.raises(UpstreamUnavailable, match=str(status)):
        writer(server).clear_fault("payment")
    assert server.deployments == before
    assert not [r for r in server.requests if r[0] == "PATCH"]


def test_refused_connection_does_not_fall_back_to_a_restart(server):
    server.down = True
    with pytest.raises(UpstreamUnavailable):
        writer(server).clear_fault("payment")
    assert not [r for r in server.requests if r[0] == "PATCH"]


def test_fallback_that_is_not_permitted_reports_the_failure(server):
    server.fail["/proxy/"] = 503
    server.fail["/deployments/payment"] = 403
    with pytest.raises(UpstreamUnavailable, match="403"):
        writer(server).clear_fault("payment")


def test_set_env_keeps_the_image_and_every_other_setting(server):
    before = copy.deepcopy(server.patched_template("payment")["spec"]["containers"][0])
    writer(server).set_env("payment", {"CRASH_ON_START": "1"})
    container = server.patched_template("payment")["spec"]["containers"][0]
    assert container["image"] == before["image"] and container["envFrom"] == before["envFrom"]
    assert container["resources"] == before["resources"] and container["securityContext"] == before["securityContext"]
    env = {item["name"]: item for item in container["env"]}
    assert env["CRASH_ON_START"]["value"] == "1"
    assert env["SHOP_DB_URL"]["valueFrom"]["secretKeyRef"]["name"] == "shop-db-credentials", "the secret reference must survive"


def test_set_env_replaces_a_value_rather_than_adding_a_duplicate(server):
    control = writer(server)
    control.set_env("payment", {"CRASH_ON_START": "1"})
    control.set_env("payment", {"CRASH_ON_START": "0"})
    values = [e["value"] for e in server.patched_template("payment")["spec"]["containers"][0]["env"] if e["name"] == "CRASH_ON_START"]
    assert values == ["0"]


def test_kill_deletes_only_that_service(server):
    assert writer(server).kill("payment") == {"ok": True, "deleted": 1}
    assert {p["metadata"]["labels"]["app"] for p in server.pods} == set(server.deployments) - {"payment"}


@pytest.mark.parametrize("status", [403, 404, 503])
@pytest.mark.parametrize(
    "write", [lambda c: c.restart("payment"), lambda c: c.scale("payment", 2), lambda c: c.kill("payment"), lambda c: c.set_env("payment", {"X": "1"}), lambda c: c.set_fault("payment", {"cpu_burn": True}), lambda c: c.stop_database()],
    ids=["restart", "scale", "kill", "set_env", "set_fault", "stop_database"],
)
def test_write_errors_become_the_one_known_failure(server, status, write):
    server.fail["/"] = status
    with pytest.raises(UpstreamUnavailable, match=str(status)):
        write(writer(server))


def test_refused_connection_on_a_write_is_reported(server):
    server.down = True
    with pytest.raises(UpstreamUnavailable):
        writer(server).restart("payment")


# --- rbac.yaml really limits each identity ---


def test_remediator_can_restart_and_scale_what_it_should(server):
    control = writer(server, REMEDIATOR)
    control.restart("payment")
    control.scale("payment", 2)
    control.restart("shop-db")
    assert server.deployments["payment"]["spec"]["replicas"] == 2


@pytest.mark.parametrize(
    "denied",
    [lambda c: c.scale("shop-db", 0), lambda c: c.stop_database(), lambda c: c.restart("traffic-generator"), lambda c: c.scale("traffic-generator", 2), lambda c: c.kill("payment"), lambda c: c.set_fault("payment", {"cpu_burn": True}), lambda c: c.clear_fault("payment")],
    ids=["scale_db", "stop_db", "restart_traffic", "scale_traffic", "kill", "set_fault", "clear_fault"],
)
def test_remediator_cannot_go_beyond_its_role(server, denied):
    with pytest.raises(UpstreamUnavailable, match="403"):
        denied(writer(server, REMEDIATOR))


@pytest.mark.parametrize(
    "denied",
    [lambda c: c.restart("payment"), lambda c: c.scale("payment", 2), lambda c: c.kill("payment"), lambda c: c.set_fault("payment", {"cpu_burn": True}), lambda c: c.set_env("payment", {"X": "1"})],
    ids=["restart", "scale", "kill", "set_fault", "set_env"],
)
def test_investigator_cannot_change_anything(server, denied):
    with pytest.raises(UpstreamUnavailable, match="403"):
        denied(writer(server, INVESTIGATOR))


def test_fault_lab_cannot_restart_the_traffic_generator(server):
    with pytest.raises(UpstreamUnavailable, match="403"):
        writer(server).restart("traffic-generator")


def test_fault_lab_cannot_read_cluster_state_it_has_no_role_for(server):
    core, _ = _apis(server, FAULTLAB)
    with pytest.raises(client.ApiException) as failure:
        core.list_node(_request_timeout=5)
    assert failure.value.status == 403


# --- The fault lab, end to end on the real client ---


@pytest.fixture
def lab(server, monkeypatch):
    """One experiment that finds no incident, so it goes straight from injecting to clearing."""
    monkeypatch.setattr(faultlab, "get_lab_control", lambda: writer(server))
    monkeypatch.setattr(FaultLab, "_is_healthy", staticmethod(lambda: True))
    monkeypatch.setattr(faultlab, "DETECTION_TIMEOUT", 0)
    return FaultLab()


def _finished_run(db, run_id) -> FaultInjectionRun:
    db.expire_all()
    return db.get(FaultInjectionRun, run_id)


def test_lab_injects_and_clears_a_fault_switch_scenario(lab, server, db):
    run = _finished_run(db, lab.run_one(SCENARIOS["http_500"], None))
    assert (run.status, run.notes) == ("missed", None) and run.cleared_at and server.faults == {}


def test_lab_recovers_from_a_readiness_fault(lab, server, db):
    run = _finished_run(db, lab.run_one(SCENARIOS["readiness_failure"], None))
    assert run.cleared_at and server.faults == {}
    assert "rootcause/restartedAt" in server.patched_template("inventory")["metadata"]["annotations"]


def test_failed_injection_closes_the_run_and_says_why(lab, server, db):
    server.fail["/proxy/"] = 403
    run = _finished_run(db, lab.run_one(SCENARIOS["http_500"], None))
    assert run.status == "failed" and "403" in run.notes and run.cleared_at


def test_failed_clear_closes_the_run_and_says_why(lab, server, db, monkeypatch):
    real = FakeApiServer._fault

    def refuse_clear(self, method, name, kw):
        return Reply(403, status_body(403, "Forbidden"), "Forbidden") if method == "DELETE" else real(self, method, name, kw)

    monkeypatch.setattr(FakeApiServer, "_fault", refuse_clear)
    run = _finished_run(db, lab.run_one(SCENARIOS["http_500"], None))
    assert run.status == "missed" and "403" in run.notes and run.cleared_at


# --- Choosing and loading the runtime ---


def _settings(**values):
    defaults = {"runtime": "kubernetes", "kube_context": "rootcause", "kube_namespace": "shop", "kubeconfig_path": "", "remediator_kubeconfig_path": "", "faultlab_kubeconfig_path": "", "supervisor_url": "http://127.0.0.1:7000"}
    return SimpleNamespace(**{**defaults, **values})


def test_read_gateway_needs_its_own_kubeconfig_rather_than_the_users(monkeypatch):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    with pytest.raises(UpstreamUnavailable, match="KUBECONFIG_PATH"):
        registry.get_gateway.__wrapped__()


@pytest.mark.parametrize("getter", ["get_control", "get_lab_control"])
def test_write_access_needs_its_own_kubeconfig(monkeypatch, getter):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings())
    with pytest.raises(RuntimeError, match="restricted kubeconfig"):
        getattr(registry, getter).__wrapped__()


def test_local_runtime_needs_no_kubeconfig(monkeypatch):
    monkeypatch.setattr(registry, "get_settings", lambda: _settings(runtime="local"))
    assert isinstance(registry.get_gateway.__wrapped__(), LocalGateway)


def test_missing_kubeconfig_file_gives_a_clear_failure(tmp_path):
    with pytest.raises(UpstreamUnavailable, match="kubeconfig"):
        KubernetesGateway("rootcause", str(tmp_path / "none"), "shop")


def test_context_missing_from_the_kubeconfig_gives_a_clear_failure(tmp_path):
    path = tmp_path / "config"
    path.write_text("apiVersion: v1\nkind: Config\ncontexts: [{name: other, context: {cluster: c, user: u}}]\nclusters: [{name: c, cluster: {server: 'http://x'}}]\nusers: [{name: u, user: {}}]\n", encoding="utf-8")
    with pytest.raises(UpstreamUnavailable, match="kubeconfig"):
        KubernetesControl("rootcause", str(path), "shop")


def test_another_context_is_refused_before_any_kubeconfig_is_read(tmp_path):
    with pytest.raises(WrongClusterError):
        KubernetesGateway("devops-multinode", str(tmp_path / "none"), "shop")
