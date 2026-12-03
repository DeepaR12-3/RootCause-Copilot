"""Print each diagnosis mode's result per scenario for one batch, from stored rows. Read-only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.database.session import SessionLocal  # noqa: E402
from app.models import DiagnosisResult, FaultInjectionRun  # noqa: E402

batch = sys.argv[1]
with SessionLocal() as db:
    for run in db.query(FaultInjectionRun).filter(FaultInjectionRun.batch_id == batch, FaultInjectionRun.incident_id.isnot(None)).order_by(FaultInjectionRun.injected_at):
        print(f"\n{run.scenario} expected={run.expected_cause}")
        for d in db.query(DiagnosisResult).filter_by(incident_id=run.incident_id).order_by(DiagnosisResult.created_at):
            ranked = sorted(d.hypotheses, key=lambda h: h.rank)
            causes = ", ".join(f"{h.cause_category}/{h.support_level}/{h.origin}" for h in ranked) or "undetermined"
            report = d.validator_report or {}
            print(
                f"  {d.mode:9}{(d.model_name or '-'):14}{d.status:7}{(d.duration_ms or 0) / 1000:6.1f}s llm={d.llm_status} removed={len(report.get('removed_citations', []))}"
                f" retrieved={len(report.get('retrieved', []))} err={str(report.get('llm_error') or d.error or '')[:70]} -> {causes}"
            )
