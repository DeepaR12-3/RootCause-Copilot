from datetime import UTC, datetime, timedelta

import pytest
from app.collectors.base import ClusterEvent, DeploymentInfo, PodInfo
from app.collectors.metrics import ServiceMetrics
from app.core.responses import UpstreamUnavailable
from app.detection.engine import Signal, Thresholds, evaluate
from app.detection.worker import Detector, choose_primary
from app.models import DiagnosisResult, Incident, IncidentEvidence

pytestmark = pytest.mark.requires_db

NOW = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
T = Thresholds()


def pod(name="payment", status="Running", ready=True, restarts=0, last_exit=None):
    return PodInfo(name=name, service=name, namespace="shop", status=status, ready=ready, restart_count=restarts, last_exit=last_exit)


def types(signals):
    return {s.type for s in signals}


def run(pods=(), deployments=(), events=(), metrics=None, previous=None, thresholds=T):
    return evaluate(list(pods), list(deployments), list(events), metrics or {}, previous or {}, thresholds, NOW)


def test_healthy_system_produces_no_signals():
    metrics = {"payment": ServiceMetrics("payment", up=1, cpu_percent=5, memory_bytes=50, memory_limit_bytes=100, request_rate=2, error_ratio=0, latency_p95=0.05)}
    assert run([pod()], metrics=metrics) == []


@pytest.mark.parametrize(
    ("status", "expected"),
    [("CrashLoopBackOff", "crash_loop"), ("ImagePullBackOff", "image_pull_failure"), ("ErrImagePull", "image_pull_failure"), ("Stopped", "service_unavailable")],
)
def test_pod_status_signals(status, expected):
    assert expected in types(run([pod(status=status, ready=False)]))


def test_recent_oom_is_detected_but_old_oom_is_not():
    recent = {"reason": "OOMKilled", "finished_at": (NOW - timedelta(seconds=30)).isoformat()}
    old = {"reason": "OOMKilled", "finished_at": (NOW - timedelta(hours=1)).isoformat()}
    assert "oom_killed" in types(run([pod(last_exit=recent)]))
    assert "oom_killed" not in types(run([pod(last_exit=old)]))


def test_not_ready_while_running_is_a_readiness_failure():
    assert "readiness_failure" in types(run([pod(ready=False)]))


def test_restart_spike_needs_a_baseline():
    assert "restart_spike" not in types(run([pod(restarts=5)]))
    assert "restart_spike" in types(run([pod(restarts=5)], previous={"payment": 4}))
    assert "restart_spike" not in types(run([pod(restarts=5)], previous={"payment": 5}))


def test_scheduling_and_rollout_failures():
    event = ClusterEvent(NOW.isoformat(), "payment", "Warning", "FailedScheduling", "0/1 nodes available")
    assert "scheduling_failure" in types(run(events=[event]))
    deployment = DeploymentInfo("payment", "shop", 1, 0, [{"reason": "ProgressDeadlineExceeded", "message": "stuck"}])
    assert "rollout_failure" in types(run(deployments=[deployment]))


@pytest.mark.parametrize(
    ("metric", "expected"),
    [
        (ServiceMetrics("a", cpu_percent=95), "high_cpu"),
        (ServiceMetrics("a", memory_bytes=90, memory_limit_bytes=100), "high_memory"),
        (ServiceMetrics("a", error_ratio=0.5, request_rate=1), "http_5xx_spike"),
        (ServiceMetrics("a", latency_p95=2.0), "high_latency"),
        (ServiceMetrics("a", upstream_latency_p95=2.0), "high_latency"),
        (ServiceMetrics("a", db_error_rate=0.2), "db_connection_failure"),
        (ServiceMetrics("a", upstream_timeout_rate=0.2), "service_connectivity_failure"),
        (ServiceMetrics("a", up=0), "service_unavailable"),
    ],
)
def test_metric_signals(metric, expected):
    assert expected in types(run(metrics={"a": metric}))


def test_thresholds_are_configurable():
    metric = {"a": ServiceMetrics("a", cpu_percent=50)}
    assert "high_cpu" not in types(run(metrics=metric))
    assert "high_cpu" in types(run(metrics=metric, thresholds=Thresholds(cpu_percent=40)))


def test_error_ratio_without_traffic_is_ignored():
    assert "http_5xx_spike" not in types(run(metrics={"a": ServiceMetrics("a", error_ratio=1.0, request_rate=0.0)}))


def test_traffic_generator_is_never_an_incident():
    assert run([pod(name="traffic-generator", status="CrashLoopBackOff", ready=False)]) == []


def test_primary_prefers_specific_signal_and_deepest_service():
    symptom = Signal("http_5xx_spike", "storefront", "warning", "x")
    cause = Signal("service_unavailable", "shop-db", "critical", "x")
    assert choose_primary([symptom, cause]).service == "shop-db"
    shallow = Signal("db_connection_failure", "storefront", "critical", "x")
    deep = Signal("db_connection_failure", "payment", "critical", "x")
    assert choose_primary([shallow, deep]).service == "payment"


def test_detector_opens_merges_collects_and_resolves(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    gateway.pod_list = [pod("storefront"), pod("payment"), pod("inventory"), pod("shop-db")]
    detector.poll(db, NOW)
    assert db.query(Incident).count() == 0

    # Symptom first; the real culprit appears one poll later and takes over the incident's label.
    metrics.values = {"storefront": ServiceMetrics("storefront", error_ratio=0.9, request_rate=2)}
    detector.poll(db, NOW + timedelta(seconds=15))
    incident = db.query(Incident).one()
    assert incident.service_name == "storefront"

    gateway.pod_list[3] = pod("shop-db", status="Stopped", ready=False)
    metrics.values["payment"] = ServiceMetrics("payment", db_error_rate=1.0)
    detector.poll(db, NOW + timedelta(seconds=30))
    db.refresh(incident)
    assert db.query(Incident).count() == 1, "related signals must merge into one incident"
    assert incident.service_name == "shop-db"
    assert set(incident.affected_services) == {"storefront", "payment", "shop-db"}

    # After the settle time, evidence freezes and a rules diagnosis is queued.
    detector.poll(db, NOW + timedelta(seconds=45))
    db.refresh(incident)
    assert incident.evidence_collected_at is not None
    assert db.query(IncidentEvidence).filter_by(incident_id=incident.id).count() > 0
    assert db.query(DiagnosisResult).filter_by(incident_id=incident.id, mode="rules").count() == 1

    # Recovery: resolved only after several clean polls.
    gateway.pod_list[3] = pod("shop-db")
    metrics.values = {}
    for step in range(1, 4):
        detector.poll(db, NOW + timedelta(seconds=45 + step * 15))
        db.refresh(incident)
        assert incident.status == "open"
    detector.poll(db, NOW + timedelta(seconds=45 + 4 * 15))
    db.refresh(incident)
    assert incident.status == "resolved"


def test_unrelated_services_get_separate_incidents(db, gateway, metrics, traces):
    detector = Detector(gateway, metrics, traces)
    metrics.values = {"unknown-a": ServiceMetrics("unknown-a", cpu_percent=99), "unknown-b": ServiceMetrics("unknown-b", cpu_percent=99)}
    detector.poll(db, NOW)
    detector.poll(db, NOW + timedelta(seconds=15))  # High CPU must persist for two polls.
    assert db.query(Incident).count() == 2


def test_prometheus_outage_is_not_treated_as_all_clear(db, gateway, traces):
    class DownMetrics:
        def snapshot(self):
            raise UpstreamUnavailable("prometheus", "down")

    detector = Detector(gateway, DownMetrics(), traces)
    gateway.pod_list = [pod(status="CrashLoopBackOff", ready=False)]
    assert "crash_loop" in types(detector.poll(db, NOW))


def test_runtime_outage_skips_the_poll_without_error(db, metrics, traces):
    class DownGateway:
        def pods(self):
            raise UpstreamUnavailable("supervisor", "down")

    assert Detector(DownGateway(), metrics, traces).poll(db, NOW) == []
    assert db.query(Incident).count() == 0
