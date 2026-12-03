"""Print recent incidents and their diagnoses, for checking results from a terminal."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.database.session import SessionLocal  # noqa: E402
from app.models import DiagnosisResult, FaultInjectionRun, Incident  # noqa: E402

count = int(sys.argv[1]) if len(sys.argv) > 1 else 3
with SessionLocal() as db:
    for incident in db.query(Incident).order_by(Incident.detected_at.desc()).limit(count):
        run = db.query(FaultInjectionRun).filter_by(incident_id=incident.id).first()
        print(f"\n{incident.title} [{incident.status}] affected={incident.affected_services} evidence={len(incident.evidence)}")
        print("  signals:", sorted({s["type"] + "@" + s["service"] for s in incident.signals}))
        if run:
            print(f"  experiment: {run.scenario} expected={run.expected_cause}")
        for diagnosis in db.query(DiagnosisResult).filter_by(incident_id=incident.id).order_by(DiagnosisResult.created_at):
            print(f"  {diagnosis.mode} {diagnosis.status} llm={diagnosis.llm_status} {diagnosis.duration_ms} ms undetermined={diagnosis.undetermined} error={diagnosis.error}")
            for hypothesis in sorted(diagnosis.hypotheses, key=lambda h: h.rank):
                print(f"    {hypothesis.rank}. {hypothesis.cause_category} ({hypothesis.support_level}, {hypothesis.origin}, {len(hypothesis.citations)} citations): {hypothesis.explanation[:150]}")
