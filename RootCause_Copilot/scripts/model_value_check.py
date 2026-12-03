"""What did the model actually add in combined mode? Counts, plus sample explanations to read. Read-only."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import SessionLocal  # noqa: E402
from app.models import DiagnosisResult, FaultInjectionRun, HypothesisCitation, RootCauseHypothesis  # noqa: E402

batch = sys.argv[1]
result = {}
with SessionLocal() as db:
    incidents = [r.incident_id for r in db.query(FaultInjectionRun).filter(FaultInjectionRun.batch_id == batch, FaultInjectionRun.incident_id.isnot(None))]
    for model in ("llama3.2:1b", "qwen2.5:1.5b"):
        rows = db.query(DiagnosisResult).filter(DiagnosisResult.incident_id.in_(incidents), DiagnosisResult.mode == "combined", DiagnosisResult.model_name == model, DiagnosisResult.prompt_version == "v2-rules-rank").all()
        ids = [d.id for d in rows]
        hypotheses = db.query(RootCauseHypothesis).filter(RootCauseHypothesis.diagnosis_id.in_(ids)).all()
        result[model] = {
            "analyses": len(rows),
            "llm_ok": sum(1 for d in rows if d.llm_status == "ok"),
            "llm_failed": sum(1 for d in rows if d.llm_status == "failed"),
            "llm_no_valid": sum(1 for d in rows if d.llm_status == "no_valid_hypotheses"),
            "analyses_with_model_explanation_on_top_cause": sum(1 for d in rows if d.hypotheses and "Model's reading:" in sorted(d.hypotheses, key=lambda h: h.rank)[0].explanation),
            "analyses_with_documents_retrieved": sum(1 for d in rows if (d.validator_report or {}).get("retrieved")),
            "document_citations_by_model": db.query(HypothesisCitation).filter(HypothesisCitation.hypothesis_id.in_([h.id for h in hypotheses]), HypothesisCitation.chunk_id.isnot(None)).count(),
            "extra_llm_only_hypotheses": sum(1 for h in hypotheses if h.origin == "llm"),
            "samples": [sorted(d.hypotheses, key=lambda h: h.rank)[0].explanation[:260] for d in rows if d.llm_status == "ok" and d.hypotheses][:3],
        }
(ROOT / "reports" / "evaluations" / "model_value_check.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(json.dumps(result, indent=1))
