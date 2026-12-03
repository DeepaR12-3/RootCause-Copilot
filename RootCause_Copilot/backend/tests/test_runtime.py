"""Context safety, allowlist, lab safety and scenario checks. The Kubernetes client's behaviour is
tested in test_kubernetes_client.py. These tests do NOT prove behaviour against a real cluster."""
import pytest
from app.collectors.kubernetes_runtime import KubernetesControl, KubernetesGateway, WrongClusterError, check_context
from app.collectors.traces import FileTraceSource
from app.diagnosis.taxonomy import CAUSES
from app.remediation.allowlist import RECOMMENDATIONS, ActionNotAllowed, validate_action
from app.services.faultlab import SCENARIOS, FaultLab, LabBusy


def test_only_the_rootcause_context_is_allowed():
    check_context("rootcause")
    for other in ("minikube", "devops-multinode", "production", ""):
        with pytest.raises(WrongClusterError):
            check_context(other)


def test_control_refuses_another_cluster_before_connecting():
    with pytest.raises(WrongClusterError):
        KubernetesControl("devops-multinode", "", "shop")
    with pytest.raises(WrongClusterError):
        KubernetesGateway("minikube", "", "shop")


# --- Allowlist ---


@pytest.mark.parametrize(
    ("action", "target", "params"),
    [
        ("rm -rf /", "payment", {}),
        ("kubectl delete", "payment", {}),
        ("restart_deployment", "kube-system", {}),
        ("restart_deployment", "payment; rm -rf /", {}),
        ("scale_deployment", "payment", {"replicas": 0}),
        ("scale_deployment", "payment", {"replicas": 100}),
        ("scale_deployment", "payment", {"replicas": "3; drop"}),
        ("scale_deployment", "payment", {"replicas": True}),
        ("scale_deployment", "shop-db", {"replicas": 2}),
    ],
)
def test_allowlist_refuses(action, target, params):
    with pytest.raises(ActionNotAllowed):
        validate_action(action, target, params)


def test_allowlist_drops_unknown_parameters():
    assert validate_action("restart_deployment", "payment", {"command": "rm -rf /"}) == {}


def test_every_cause_has_a_recommendation():
    assert set(CAUSES) == set(RECOMMENDATIONS)


# --- Fault lab ---


def test_ten_fault_scenarios_and_a_control_exist():
    faults = [s for s in SCENARIOS.values() if s.expected_cause]
    assert len(faults) == 10 and SCENARIOS["control"].expected_cause is None
    assert all(s.expected_cause in CAUSES for s in faults)


def test_every_scenario_can_inject_and_clear(control):
    for scenario in SCENARIOS.values():
        scenario.inject(control)
        scenario.clear(control)
    assert ("stop_database",) in control.calls and ("start_database",) in control.calls


def test_evidence_text_never_reveals_the_fault_lab():
    """The analyser must not be handed the answer. Check what faults put into logs and state."""
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "sample-services" / "shop_common.py").read_text(encoding="utf-8")
    messages = re.findall(r'logger\.(?:error|warning|exception|info)\(\s*"([^"]+)"', source)
    assert messages
    assert not [m for m in messages if re.search(r"inject|fault|chaos|experiment|scenario", m, re.IGNORECASE)]


def test_unknown_scenario_is_refused():
    with pytest.raises(KeyError):
        FaultLab().start_batch(["no_such_fault"], 1)


def test_only_one_batch_runs_at_a_time(monkeypatch):
    import threading

    lab = FaultLab()
    release = threading.Event()
    monkeypatch.setattr(lab, "_run_batch", lambda *_: release.wait(5))
    lab.start_batch(["control"], 1)
    with pytest.raises(LabBusy):
        lab.start_batch(["control"], 1)
    release.set()


# --- Traces ---


def test_file_trace_source_groups_spans_and_finds_errors(tmp_path):
    import json

    path = tmp_path / "spans.jsonl"
    spans = [
        {"trace_id": "t1", "span_id": "a", "parent_id": None, "name": "POST /checkout", "service": "storefront", "start": 100.0, "end": 100.5, "error": True},
        {"trace_id": "t1", "span_id": "b", "parent_id": "a", "name": "POST /pay", "service": "payment", "start": 100.1, "end": 100.4, "error": True},
        {"trace_id": "t2", "span_id": "c", "parent_id": None, "name": "GET /products", "service": "storefront", "start": 200.0, "end": 200.1, "error": False},
    ]
    path.write_text("\n".join(json.dumps(s) for s in spans) + "\n{broken", encoding="utf-8")
    source = FileTraceSource(path)
    all_traces = source.traces(None, 0, 1000)
    assert [t.trace_id for t in all_traces] == ["t2", "t1"]
    assert all_traces[1].root == "POST /checkout" and all_traces[1].error and all_traces[1].duration_ms == 500.0
    assert [t.trace_id for t in source.traces("payment", 0, 1000)] == ["t1"]
    assert source.traces(None, 500, 1000) == []
