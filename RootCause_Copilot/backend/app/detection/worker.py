"""Polling loop: read state, evaluate rules, correlate signals into incidents, collect evidence."""
import logging
import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.collectors.base import depth, related
from app.collectors.evidence import EvidenceCollector
from app.core.config import get_settings
from app.core.responses import UpstreamUnavailable
from app.database.session import session_scope
from app.detection.engine import SIGNAL_PRIORITY, TITLES, Signal, evaluate, host_pressure
from app.models import DiagnosisResult, Incident
from app.services.runtime_state import state
from app.services.settings_store import load_thresholds

logger = logging.getLogger(__name__)

MERGE_WINDOW = timedelta(seconds=180)
EVIDENCE_SETTLE = timedelta(seconds=20)  # Let knock-on symptoms appear before freezing evidence.
SEVERITY_RANK = {"info": 0, "warning": 1, "critical": 2}
DOWN_SIGNALS = {"service_unavailable", "crash_loop", "oom_killed", "image_pull_failure", "scheduling_failure"}
# Readings that can spike briefly on a busy laptop. Alone, they must persist before opening an incident.
SOFT_SIGNALS = {"high_latency", "high_cpu", "high_memory"}
SUSTAIN_POLLS = 2


def _priority(signal_type: str) -> int:
    return SIGNAL_PRIORITY.index(signal_type) if signal_type in SIGNAL_PRIORITY else len(SIGNAL_PRIORITY)


def choose_primary(signals: list[Signal]) -> Signal:
    """A component that is actually down, deepest in the call chain, explains the complaints of
    everything above it. Otherwise the most specific signal wins, then the deepest service."""
    down = [s for s in signals if s.type in DOWN_SIGNALS]
    if down:
        return min(down, key=lambda s: (-depth(s.service), _priority(s.type)))
    return min(signals, key=lambda s: (_priority(s.type), -depth(s.service)))


def _matches(incident: Incident, signal: Signal) -> bool:
    return any(related(signal.service, name) for name in [incident.service_name, *incident.affected_services])


def _merge_signals(existing: list[dict], signals: list[Signal], now: datetime) -> list[dict]:
    merged = {(item["type"], item["service"]): item for item in existing}
    for signal in signals:
        key = (signal.type, signal.service)
        if key in merged:
            merged[key]["last_seen"] = now.isoformat()
            merged[key]["count"] = merged[key].get("count", 1) + 1
        else:
            merged[key] = {**signal.to_dict(), "first_seen": now.isoformat(), "last_seen": now.isoformat(), "count": 1}
    return list(merged.values())


class Detector:
    def __init__(self, gateway, metrics, traces) -> None:
        self.gateway, self.metrics = gateway, metrics
        self.collector = EvidenceCollector(gateway, metrics, traces)
        self.previous_restarts: dict[str, int] = {}
        self.clean_polls: dict = {}
        self.soft_streaks: dict[tuple[str, str], int] = {}

    def _gate_soft_signals(self, signals: list[Signal], metric_snapshot: dict, thresholds) -> tuple[list[Signal], dict]:
        """Hard signals (a crash, a failed request) always pass. Soft ones pass if they persist, or
        if they accompany a related hard signal, where they add context. Latency is held while the
        whole host is busy: the services aren't the cause, and the cause is outside this application."""
        present = {(s.type, s.service) for s in signals if s.type in SOFT_SIGNALS}
        self.soft_streaks = {key: self.soft_streaks.get(key, 0) + 1 for key in present}
        hard = [s for s in signals if s.type not in SOFT_SIGNALS]
        busy = host_pressure(metric_snapshot, thresholds)
        kept, held = list(hard), []
        for signal in signals:
            if signal.type not in SOFT_SIGNALS:
                continue
            with_hard = any(related(signal.service, other.service) for other in hard)
            sustained = self.soft_streaks[(signal.type, signal.service)] >= SUSTAIN_POLLS
            if signal.type == "high_latency" and busy and not with_hard:
                held.append(signal.type)
            elif with_hard or sustained:
                kept.append(signal)
            else:
                held.append(signal.type)
        return kept, {"held_signals": held, "host_pressure": busy}

    def poll(self, db: Session, now: datetime | None = None) -> list[Signal]:
        """One detection cycle. Missing data never produces a false 'all clear' or a false alarm."""
        now = now or datetime.now(UTC)
        try:
            pods = self.gateway.pods()
            deployments = self.gateway.deployments()
            events = self.gateway.events()
        except UpstreamUnavailable as exc:
            logger.warning("Cluster state unavailable; skipping poll: %s", exc)
            state.last_poll = {"time": now.isoformat(), "ok": False, "error": str(exc)}
            return []
        try:
            metric_snapshot = self.metrics.snapshot()
        except UpstreamUnavailable as exc:
            logger.warning("Metrics unavailable; using cluster state only: %s", exc)
            metric_snapshot = {}

        thresholds = load_thresholds(db)
        raw_signals = evaluate(pods, deployments, events, metric_snapshot, self.previous_restarts, thresholds, now)
        signals, gate = self._gate_soft_signals(raw_signals, metric_snapshot, thresholds)
        self.previous_restarts = {pod.name: pod.restart_count for pod in pods}
        self._apply(db, signals, now)
        self._collect_due_evidence(db, now)
        state.last_poll = {"time": now.isoformat(), "ok": True, "signals": len(signals), **gate}
        return signals

    def _apply(self, db: Session, signals: list[Signal], now: datetime) -> None:
        open_incidents = db.query(Incident).filter(Incident.status == "open").order_by(Incident.detected_at).all()
        unmatched = list(signals)
        touched = set()
        for incident in open_incidents:
            matching = [s for s in unmatched if _matches(incident, s)]
            if matching and now - incident.last_seen_at <= MERGE_WINDOW + timedelta(seconds=60):
                unmatched = [s for s in unmatched if s not in matching]
                self._update(incident, matching, now)
                touched.add(incident.id)
        if unmatched:
            for group in self._group(unmatched):
                incident = self._create(db, group, now)
                touched.add(incident.id)
                logger.info("Incident opened: %s", incident.title)
        for incident in open_incidents:
            if incident.id in touched:
                self.clean_polls[incident.id] = 0
                continue
            self.clean_polls[incident.id] = self.clean_polls.get(incident.id, 0) + 1
            if self.clean_polls[incident.id] >= get_settings().resolve_after_clean_polls:
                incident.status, incident.resolved_at = "resolved", now
                self.clean_polls.pop(incident.id, None)
                logger.info("Incident resolved: %s", incident.title)
        db.flush()

    @staticmethod
    def _group(signals: list[Signal]) -> list[list[Signal]]:
        groups: list[list[Signal]] = []
        for signal in signals:
            for group in groups:
                if any(related(signal.service, other.service) for other in group):
                    group.append(signal)
                    break
            else:
                groups.append([signal])
        return groups

    @staticmethod
    def _describe(incident: Incident, signals: list[Signal]) -> None:
        primary = choose_primary(signals)
        incident.service_name = primary.service
        incident.type = primary.type
        incident.title = f"{TITLES.get(primary.type, primary.type)} on {primary.service}"
        incident.affected_services = sorted({s.service for s in signals})
        incident.severity = max((s.severity for s in signals), key=SEVERITY_RANK.__getitem__)

    def _create(self, db: Session, signals: list[Signal], now: datetime) -> Incident:
        incident = Incident(detected_at=now, last_seen_at=now, signals=_merge_signals([], signals, now))
        self._describe(incident, signals)
        db.add(incident)
        db.flush()
        self.clean_polls[incident.id] = 0
        return incident

    def _update(self, incident: Incident, signals: list[Signal], now: datetime) -> None:
        incident.signals = _merge_signals(incident.signals, signals, now)
        incident.last_seen_at = now
        if incident.evidence_collected_at is None:
            # The label can still improve until evidence is frozen, e.g. when the real
            # culprit appears one poll after its symptoms.
            all_signals = [
                Signal(s["type"], s["service"], s["severity"], s["message"], s.get("value"))
                for s in incident.signals
            ]
            self._describe(incident, all_signals)

    def _collect_due_evidence(self, db: Session, now: datetime) -> None:
        due = (
            db.query(Incident)
            .filter(Incident.evidence_collected_at.is_(None), Incident.detected_at <= now - EVIDENCE_SETTLE)
            .all()
        )
        for incident in due:
            self.collector.collect(db, incident)
            # Rules are fast and need no LLM, so every incident gets a diagnosis right away.
            db.add(DiagnosisResult(incident_id=incident.id, mode="rules", status="queued"))
            logger.info("Evidence frozen for: %s", incident.title)
        db.flush()


class DetectionLoop:
    def __init__(self, detector: Detector, interval: int) -> None:
        self.detector, self.interval = detector, interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="detection", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            # While the LLM uses the CPU, latency signals would be caused by our own analysis.
            if state.analysis_active:
                state.last_poll = {"time": datetime.now(UTC).isoformat(), "ok": True, "paused": "analysis running"}
                continue
            try:
                with session_scope() as db:
                    self.detector.poll(db)
            except Exception:
                logger.exception("Detection poll failed")
