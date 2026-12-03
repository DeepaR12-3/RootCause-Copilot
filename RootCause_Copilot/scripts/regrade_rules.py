"""Re-run the current rules over ALL saved evidence, including incidents outside any experiment,
and write a before/after comparison to reports/evaluations/rules_regrade.md and .json.

Reads frozen evidence and adds new diagnosis rows. Old results stay. Run with the backend stopped or idle;
it takes well under a minute and needs no model.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import session_scope  # noqa: E402
from app.diagnosis.pipeline import run_analysis  # noqa: E402
from app.diagnosis.rules import RULES_VERSION  # noqa: E402
from app.models import DiagnosisResult, FaultInjectionRun, Incident  # noqa: E402
from app.services.evaluation import sync_scores  # noqa: E402


def summary(diagnosis) -> list[str]:
    if diagnosis is None:
        return []
    return [f"{h.cause_category} ({h.support_level})" for h in sorted(diagnosis.hypotheses, key=lambda h: h.rank)]


rows = []
with session_scope() as db:
    runs = {r.incident_id: r for r in db.query(FaultInjectionRun).filter(FaultInjectionRun.incident_id.isnot(None)).all()}
    for incident in db.query(Incident).filter(Incident.evidence_collected_at.isnot(None)).order_by(Incident.detected_at).all():
        before = db.query(DiagnosisResult).filter_by(incident_id=incident.id, mode="rules", status="done").order_by(DiagnosisResult.created_at).first()
        after = db.query(DiagnosisResult).filter_by(incident_id=incident.id, mode="rules", model_name=RULES_VERSION, status="done").first()
        if after is None:
            after = DiagnosisResult(incident_id=incident.id, mode="rules", status="running")
            db.add(after)
            db.flush()
            run_analysis(db, after)
        run = runs.get(incident.id)
        rows.append(
            {
                "detected_at": incident.detected_at.isoformat(),
                "incident": incident.title,
                "scenario": run.scenario if run else "NO FAULT (false alarm)",
                "expected": run.expected_cause if run else None,
                "before": summary(before),
                "after": summary(after),
                "undetermined_after": after.undetermined,
            }
        )
    sync_scores(db)

folder = ROOT / "reports" / "evaluations"
(folder / "rules_regrade.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
lines = [
    "# Rules v1 compared with rules v2, on the same saved evidence", "",
    "Evidence from before the fix has no host metrics, so v2 can't see host pressure in these rows.", "",
    "| Time (UTC) | Scenario | Expected | Before | After |", "|---|---|---|---|---|",
]
for row in rows:
    lines.append(f"| {row['detected_at'][11:19]} | {row['scenario']} | {row['expected'] or '-'} | {', '.join(row['before']) or 'undetermined'} | {', '.join(row['after']) or 'undetermined'} |")
(folder / "rules_regrade.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
