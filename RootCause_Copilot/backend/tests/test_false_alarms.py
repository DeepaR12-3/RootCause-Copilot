"""Regression tests for problems found in real experiments on 2026-11-01:
false alarms on a busy laptop, misdiagnosis as network latency, misleading ratings, stale evidence,
and a status client that crashed on a dropped connection."""
import importlib.util
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from app.collectors.base import PodInfo
from app.collectors.evidence import EvidenceCollector
from app.collectors.metrics import ServiceMetrics
from app.database.session import session_scope
from app.detection.engine import Thresholds, host_pressure
from app.detection.worker import Detector
from app.diagnosis.rules import run_rules, support_level
from app.models import DiagnosisResult, EvaluationRun, FaultInjectionRun, Incident
from app.services import evaluation
from test_diagnosis import NOW, event, evidence, log, metric, pod_item

pytestmark = pytest.mark.requires_db

SLOW = {"latency_p95": 0.9}


def slow_snapshot(**extra):
    return {"storefront": ServiceMetrics("storefront", **SLOW, **extra)}


def poll(detector, db, step):
    return detector.poll(db, NOW + timedelta(seconds=15 * step))


# --- Detection ---


def test_one_slow_poll_does_not_open_an_incident(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    metrics.values = slow_snapshot()
    poll(detector, db, 0)
    assert db.query(Incident).count() == 0
    metrics.values = {}
    poll(detector, db, 1)
    assert db.query(Incident).count() == 0, "a spike that ended must never become an incident"


def test_sustained_latency_does_open_an_incident(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    metrics.values = slow_snapshot()
    poll(detector, db, 0)
    poll(detector, db, 1)
    assert db.query(Incident).one().type == "high_latency"


def test_latency_is_held_while_the_host_is_busy_then_detected_if_it_outlasts_the_load(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    metrics.values = slow_snapshot(host_cpu_percent=98.0)
    for step in range(4):
        poll(detector, db, step)
    assert db.query(Incident).count() == 0
    metrics.values = slow_snapshot(host_cpu_percent=20.0)
    poll(detector, db, 4)
    assert db.query(Incident).count() == 1, "real latency must not stay hidden once the host calms down"


def test_low_host_memory_also_holds_latency(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    metrics.values = slow_snapshot(host_memory_available_bytes=100 * 1048576)
    poll(detector, db, 0)
    poll(detector, db, 1)
    assert db.query(Incident).count() == 0


def test_two_requests_scoring_at_once_both_succeed(db, monkeypatch):
    """Found in the demonstration rehearsal: opening the Evaluation page right after an analysis gave a 500."""
    incident = Incident(service_name="shop-db", type="x", title="x", severity="critical", status="resolved")
    db.add(incident)
    db.flush()
    db.add(DiagnosisResult(incident_id=incident.id, mode="rules", status="done", duration_ms=10))
    db.add(FaultInjectionRun(batch_id=uuid.uuid4(), scenario="database_failure", runtime="local", expected_cause="db_unavailable", status="detected", injected_at=NOW, detected_at=NOW, incident_id=incident.id))
    db.commit()

    # Both requests get past the "does a score exist?" check before either one saves.
    both_checked = threading.Barrier(2, timeout=20)
    relevance = evaluation._relevance

    def meet(*args):
        both_checked.wait()
        return relevance(*args)

    monkeypatch.setattr(evaluation, "_relevance", meet)

    def request():
        with session_scope() as session:
            return evaluation.sync_scores(session)

    with ThreadPoolExecutor(2) as pool:
        created = sorted(future.result() for future in [pool.submit(request), pool.submit(request)])
    assert created == [0, 1]
    assert db.query(EvaluationRun).count() == 1


def test_one_stray_database_error_is_not_a_critical_incident(db, gateway, metrics, traces):
    """Measured during a browser test: one connection timeout on a busy laptop read 0.02 errors/s."""
    detector = Detector(gateway, metrics, traces)
    metrics.values = {"inventory": ServiceMetrics("inventory", db_error_rate=0.02)}
    poll(detector, db, 0)
    assert db.query(Incident).count() == 0


def test_a_stray_database_error_with_upstream_failures_stays_visible_as_a_warning(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    metrics.values = {
        "inventory": ServiceMetrics("inventory", db_error_rate=0.02),
        "storefront": ServiceMetrics("storefront", upstream_timeout_rate=0.02),
    }
    poll(detector, db, 0)
    assert db.query(Incident).one().severity == "warning"


@pytest.mark.parametrize("rate", [0.1, 0.18, 0.22, 1.0], ids=["at-threshold", "measured-run-1", "measured-run-2", "full-outage"])
def test_real_database_failure_rates_still_open_a_critical_incident(db, gateway, metrics, traces, rate):
    detector = Detector(gateway, metrics, traces)
    metrics.values = {"inventory": ServiceMetrics("inventory", db_error_rate=rate)}
    poll(detector, db, 0)
    incident = db.query(Incident).one()
    assert (incident.type, incident.severity) == ("db_connection_failure", "critical")


def test_a_stopped_database_is_critical_even_before_any_database_errors(db, gateway, metrics, traces):
    gateway.pod_list = [PodInfo("shop-db", "shop-db", "shop", "Stopped", False)]
    detector = Detector(gateway, metrics, traces)
    metrics.values = {"inventory": ServiceMetrics("inventory", db_error_rate=0.02)}
    poll(detector, db, 0)
    assert db.query(Incident).one().severity == "critical"


def test_a_busy_host_never_hides_a_real_failure(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    gateway.pod_list = [PodInfo("payment", "payment", "shop", "CrashLoopBackOff", False, 3)]
    metrics.values = slow_snapshot(host_cpu_percent=99.0)
    poll(detector, db, 0)
    assert db.query(Incident).one().type == "crash_loop", "it must open on the first poll"


def test_latency_passes_at_once_alongside_a_related_failure(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    metrics.values = {"storefront": ServiceMetrics("storefront", latency_p95=0.9, error_ratio=0.9, request_rate=2)}
    poll(detector, db, 0)
    assert {s["type"] for s in db.query(Incident).one().signals} == {"http_5xx_spike", "high_latency"}


def test_a_single_core_busy_service_is_not_host_pressure():
    metrics = {"inventory": ServiceMetrics("inventory", cpu_percent=99.0, host_cpu_percent=55.0, host_memory_available_bytes=1e9)}
    assert host_pressure(metrics, Thresholds()) is None


def test_host_pressure_is_silent_without_host_metrics():
    assert host_pressure({"a": ServiceMetrics("a", latency_p95=9.0)}, Thresholds()) is None


# --- Diagnosis ---


def causes(items):
    return [c.cause for c in run_rules(items, NOW)]


def test_every_service_slow_is_not_called_a_network_problem():
    """The real 12:53 false alarm: all three services slow at once, with no fault."""
    items = [metric("storefront", latency_p95=1.0, upstream_latency_p95=0.9), metric("inventory", latency_p95=0.97), metric("payment", latency_p95=0.88)]
    assert causes(items) == [], "the honest answer here is undetermined"


def test_busy_host_is_named_as_the_cause_rather_than_the_network():
    items = [metric("storefront", upstream_latency_p95=0.9, latency_p95=0.9, host_cpu_percent=99.0), metric("inventory", latency_p95=0.05), metric("payment", latency_p95=0.05)]
    found = causes(items)
    assert found[0] == "host_resource_pressure" and "network_latency" not in found


def test_genuine_network_latency_is_still_found():
    items = [metric("storefront", upstream_latency_p95=0.9, host_cpu_percent=30.0), metric("inventory", latency_p95=0.05), metric("payment", latency_p95=0.05), pod_item("inventory"), pod_item("payment")]
    assert causes(items)[0] == "network_latency"


def test_timeouts_from_a_restarting_service_are_not_packet_loss():
    """The memory_pressure run: storefront's timeouts were caused by inventory being killed."""
    items = [pod_item("inventory", reason="OOMKilled", code=137), event("inventory", "OOMKilling", "over limit"), metric("storefront", upstream_timeout_rate=0.3), log("storefront", "request to inventory timed out")]
    found = causes(items)
    assert found[0] == "memory_exhaustion" and "packet_loss" not in found


def test_timeouts_with_a_down_dependency_are_not_packet_loss():
    items = [pod_item("shop-db", status="Stopped", ready=False), metric("storefront", upstream_timeout_rate=0.3)]
    assert "packet_loss" not in causes(items)


def test_a_crash_from_the_previous_experiment_is_not_blamed():
    """The database_failure and http_500 runs listed app_crash because of an exit minutes earlier."""
    old = (NOW - timedelta(seconds=135)).isoformat()
    items = [evidence("pod_status", "payment", status="Running", ready=True, last_exit={"reason": "Error", "exit_code": 78, "finished_at": old})]
    assert "app_crash" not in causes(items)


# --- Ratings ---


def test_direct_proof_rates_strong_even_from_one_source():
    best = run_rules([pod_item(reason="OOMKilled", code=137), event("payment", "OOMKilling", "over limit")], NOW)[0]
    assert best.cause == "memory_exhaustion" and support_level(best.supporting, best.conflicting, best.decisive) == "strong"


def test_contradicted_proof_is_not_strong():
    pod = pod_item()
    assert support_level([pod], [pod], decisive=True) != "strong"
    assert support_level([], [], decisive=True) != "strong"


@pytest.mark.parametrize(
    "items",
    [
        [pod_item("inventory", reason="OOMKilled", code=137), event("inventory", "OOMKilling", "x"), metric("storefront", upstream_timeout_rate=0.3), log("storefront", "request to inventory timed out")],
        [pod_item("shop-db", status="Stopped", ready=False), log("payment", "database connection failed: x"), metric("payment", db_error_rate=1.0), metric("storefront", upstream_timeout_rate=0.2)],
    ],
    ids=["memory_pressure", "database_failure"],
)
def test_the_top_cause_is_rated_at_least_as_high_as_the_rest(items):
    order = {"weak": 0, "moderate": 1, "strong": 2}
    levels = [order[support_level(c.supporting, c.conflicting, c.decisive)] for c in run_rules(items, NOW)]
    assert levels[0] == max(levels)


# --- Evidence ---


def test_old_exit_stays_out_of_the_description_and_is_not_a_warning(db, incident, gateway, metrics, traces):
    old = (incident.detected_at - timedelta(minutes=10)).isoformat()
    gateway.pod_list = [PodInfo("payment", "payment", "shop", "Running", True, 4, {"reason": "OOMKilled", "exit_code": 137, "finished_at": old})]
    item = next(i for i in EvidenceCollector(gateway, metrics, traces).collect(db, incident) if i.evidence_type == "pod_status")
    assert "OOMKilled" not in item.description and item.severity == "info"
    assert "restarts=4" in item.description


def test_recent_exit_is_reported_as_a_warning(db, incident, gateway, metrics, traces):
    gateway.pod_list = [PodInfo("payment", "payment", "shop", "Running", True, 1, {"reason": "OOMKilled", "exit_code": 137, "finished_at": incident.detected_at.isoformat()})]
    item = next(i for i in EvidenceCollector(gateway, metrics, traces).collect(db, incident) if i.evidence_type == "pod_status")
    assert "OOMKilled" in item.description and item.severity == "warning"


# --- Evaluation client ---


def _client_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "run_evaluation.py"
    spec = importlib.util.spec_from_file_location("run_evaluation", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ApiClient.RETRY_SECONDS = 0
    return module


def test_status_polling_survives_a_dropped_connection():
    attempts = []

    def handler(request):
        attempts.append(request.url.path)
        if len(attempts) < 3:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(200, json={"data": {"running": True}})

    api = _client_module().ApiClient("http://test/api", {}, transport=httpx.MockTransport(handler))
    assert api.get("/faults/status").json()["data"]["running"] is True and len(attempts) == 3


def test_status_polling_gives_up_eventually():
    def handler(_):
        raise httpx.ConnectError("refused")

    api = _client_module().ApiClient("http://test/api", {}, transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.ConnectError):
        api.get("/faults/status")


def test_starting_work_is_never_retried():
    attempts = []

    def handler(_):
        attempts.append(1)
        raise httpx.RemoteProtocolError("dropped")

    api = _client_module().ApiClient("http://test/api", {}, transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.RemoteProtocolError):
        api.post("/faults/run", json={})
    assert len(attempts) == 1, "a retried POST could start a second batch"
