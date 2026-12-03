"""Fault injection lab: inject a known fault, wait for detection, freeze evidence, clear the fault.

Safety: faults go through RuntimeControl only. In Kubernetes that control refuses every context
except "rootcause", so the lab can't touch another cluster.
Honesty: the expected cause lives only in fault_injection_runs. Analysis reads evidence, never this.
"""
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.collectors.registry import get_gateway, get_lab_control
from app.core.config import get_settings
from app.core.responses import UpstreamUnavailable
from app.database.session import session_scope
from app.models import DiagnosisResult, FaultInjectionRun, Incident
from app.services.evaluation import sync_scores

logger = logging.getLogger(__name__)

DETECTION_TIMEOUT = 150
EVIDENCE_TIMEOUT = 60
HEALTHY_TIMEOUT = 300
CONTROL_WINDOW = 150
MIN_GAP_SECONDS = 130  # Metric windows and the evidence window must clear between experiments.


@dataclass(frozen=True)
class Scenario:
    id: str
    label: str
    description: str
    target: str | None
    expected_cause: str | None
    inject: object
    clear: object
    relevant: tuple[str, ...] = field(default_factory=tuple)


def _fault(service: str, **fault):
    return lambda control: control.set_fault(service, fault)


def _clear_fault(service: str):
    return lambda control: control.clear_fault(service)


def _env(service: str, **env):
    return lambda control: control.set_env(service, env)


SCENARIOS = {
    s.id: s
    for s in (
        Scenario("pod_crash", "Pod crash", "Terminate the payment container once.", "payment", "pod_terminated",
                 lambda c: c.kill("payment"), lambda c: None, (r"payment.*(restarts=|Terminated)", r"Killing", r"terminated")),
        Scenario("container_restart", "Repeated container restart", "Payment crashes on every start.", "payment", "app_crash",
                 _env("payment", CRASH_ON_START="1"), _env("payment", CRASH_ON_START="0"),
                 (r"CrashLoopBackOff", r"BackOff", r"unrecoverable", r"exited with code", r"code 1\b")),
        Scenario("database_failure", "Database connection failure", "Stop the shop database.", "shop-db", "db_unavailable",
                 lambda c: c.stop_database(), lambda c: c.start_database(),
                 (r"shop-db", r"database connection failed", r"db_error_rate=[1-9]|db_error_rate=0\.[0-9]*[1-9]")),
        Scenario("cpu_pressure", "CPU pressure", "Burn CPU inside inventory.", "inventory", "cpu_saturation",
                 _fault("inventory", cpu_burn=True), _clear_fault("inventory"), (r"cpu_percent=", r"latency")),
        Scenario("memory_pressure", "Memory pressure", "Inventory steadily allocates memory until its limit.", "inventory",
                 "memory_exhaustion", _fault("inventory", memory_growth_mb=15), _clear_fault("inventory"),
                 (r"OOM", r"memory_bytes=", r"exceeded limit")),
        Scenario("network_latency", "Network latency", "Add 800 ms to storefront's upstream calls.", "storefront",
                 "network_latency", _fault("storefront", upstream_latency_ms=800), _clear_fault("storefront"),
                 (r"upstream_latency_p95=", r"latency_p95=")),
        Scenario("packet_loss", "Packet loss", "Lose 40% of storefront's upstream calls.", "storefront", "packet_loss",
                 _fault("storefront", upstream_loss_ratio=0.4), _clear_fault("storefront"),
                 (r"upstream_timeout_rate=", r"timed out")),
        Scenario("invalid_config", "Invalid configuration", "Give payment a non-numeric setting.", "payment", "invalid_config",
                 _env("payment", PAYMENT_TIMEOUT_SECONDS="five"), _env("payment", PAYMENT_TIMEOUT_SECONDS="5"),
                 (r"invalid configuration", r"CrashLoopBackOff", r"code 78")),
        Scenario("http_500", "HTTP 500 spike", "Payment fails 70% of requests.", "payment", "application_error",
                 _fault("payment", http_500_ratio=0.7), _clear_fault("payment"),
                 (r"unhandled exception", r"KeyError", r"error_ratio=")),
        Scenario("readiness_failure", "Readiness probe failure", "Inventory reports not ready.", "inventory", "readiness_failure",
                 _fault("inventory", ready_fail=True), _clear_fault("inventory"),
                 (r"ready=False", r"Readiness", r"readiness check failing")),
        Scenario("control", "Control (no fault)", "Inject nothing, to measure false alarms.", None, None,
                 lambda c: None, lambda c: None),
        Scenario("control_host_load", "Control (busy laptop)", "No fault in the services; the whole machine is kept busy.", None, None,
                 lambda c: c.host_load(True), lambda c: c.host_load(False)),
    )
}


class LabBusy(RuntimeError):
    pass


class FaultLab:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.progress: dict = {"running": False}
        self._last_clear = 0.0
        self._stop = threading.Event()

    def status(self) -> dict:
        return self.progress

    def start_batch(self, scenario_ids: list[str], repeats: int) -> uuid.UUID:
        for scenario_id in scenario_ids:
            if scenario_id not in SCENARIOS:
                raise KeyError(scenario_id)
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise LabBusy("An experiment is already running")
            batch_id = uuid.uuid4()
            self._stop.clear()
            self._thread = threading.Thread(target=self._run_batch, args=(batch_id, scenario_ids, repeats), name="faultlab", daemon=True)
            self._thread.start()
        return batch_id

    def stop(self) -> None:
        self._stop.set()

    def _run_batch(self, batch_id, scenario_ids, repeats) -> None:
        plan = [s for _ in range(repeats) for s in scenario_ids]
        for index, scenario_id in enumerate(plan, start=1):
            if self._stop.is_set():
                break
            self.progress = {"running": True, "batch_id": str(batch_id), "current": scenario_id, "index": index, "total": len(plan), "phase": "starting"}
            try:
                self.run_one(SCENARIOS[scenario_id], batch_id)
            except Exception:
                logger.exception("Experiment failed: %s", scenario_id)
        self.progress = {"running": False, "batch_id": str(batch_id), "finished_at": datetime.now(UTC).isoformat()}

    def _phase(self, phase: str) -> None:
        self.progress = {**self.progress, "phase": phase}

    def _wait(self, condition, timeout: float, interval: float = 3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self._stop.is_set():
            result = condition()
            if result:
                return result
            time.sleep(interval)
        return None

    @staticmethod
    def _is_healthy() -> bool:
        pods = get_gateway().pods()
        if not all(p.ready for p in pods):
            return False
        with session_scope() as db:
            return db.query(Incident).filter(Incident.status == "open").count() == 0

    def run_one(self, scenario: Scenario, batch_id) -> uuid.UUID:
        control = get_lab_control()
        self._phase("waiting for a healthy baseline")
        gap = MIN_GAP_SECONDS - (time.monotonic() - self._last_clear)
        if self._last_clear and gap > 0:
            self._stop.wait(gap)
        if not self._wait(self._is_healthy, HEALTHY_TIMEOUT):
            with session_scope() as db:
                run = FaultInjectionRun(batch_id=batch_id, scenario=scenario.id, runtime=get_settings().runtime,
                                        target_service=scenario.target, expected_cause=scenario.expected_cause,
                                        status="invalid", notes="System did not become healthy first", cleared_at=datetime.now(UTC))
                db.add(run)
            logger.warning("Skipping %s: no healthy baseline", scenario.id)
            return run.id

        with session_scope() as db:
            run = FaultInjectionRun(batch_id=batch_id, scenario=scenario.id, runtime=get_settings().runtime,
                                    target_service=scenario.target, expected_cause=scenario.expected_cause)
            db.add(run)
        injected_at = datetime.now(UTC)
        self._phase("injecting")
        try:
            scenario.inject(control)
        except UpstreamUnavailable as exc:
            with session_scope() as db:
                row = db.get(FaultInjectionRun, run.id)
                row.status, row.notes, row.cleared_at = "failed", f"Injection failed: {exc}", datetime.now(UTC)
            return run.id
        with session_scope() as db:
            db.get(FaultInjectionRun, run.id).injected_at = injected_at

        def find_incident():
            with session_scope() as db:
                return db.query(Incident.id, Incident.detected_at).filter(Incident.detected_at >= injected_at).order_by(Incident.detected_at).first()

        self._phase("waiting for detection")
        window = CONTROL_WINDOW if scenario.expected_cause is None else DETECTION_TIMEOUT
        found = self._wait(find_incident, window)

        if found:
            self._phase("waiting for evidence")

            def evidence_ready():
                with session_scope() as db:
                    return db.get(Incident, found.id).evidence_collected_at is not None

            self._wait(evidence_ready, EVIDENCE_TIMEOUT)

        # Frozen evidence means the fault can be cleared before any expensive analysis.
        self._phase("clearing fault")
        notes = None
        try:
            scenario.clear(control)
        except UpstreamUnavailable as exc:
            notes = f"Clear reported: {exc}"  # e.g. the target restarted and its fault state is gone anyway.
        self._last_clear = time.monotonic()

        with session_scope() as db:
            row = db.get(FaultInjectionRun, run.id)
            row.cleared_at = datetime.now(UTC)
            row.notes = notes
            if found:
                row.incident_id, row.detected_at = found.id, found.detected_at
                row.status = "false_positive" if scenario.expected_cause is None else "detected"
            else:
                row.status = "clean" if scenario.expected_cause is None else "missed"

        if found:
            self._phase("waiting for rule diagnosis")

            def rules_done():
                with session_scope() as db:
                    return db.query(DiagnosisResult).filter(
                        DiagnosisResult.incident_id == found.id, DiagnosisResult.mode == "rules", DiagnosisResult.status == "done"
                    ).first() is not None

            self._wait(rules_done, 30, 1.0)
        with session_scope() as db:
            sync_scores(db)
        return run.id


lab = FaultLab()
