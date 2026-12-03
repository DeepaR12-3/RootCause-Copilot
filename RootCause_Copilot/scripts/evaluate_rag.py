"""Measure retrieval and citations separately, on the incidents saved by one experiment batch.

  python scripts/evaluate_rag.py                   analyse any incident not yet done, then write the report
  python scripts/evaluate_rag.py --retrieval-only  score retrieval only; needs no model and writes nothing

Reads frozen evidence. Adds new diagnosis rows under a new version label, as a re-analysis from the
dashboard does, including the remediation proposals every analysis makes, so it runs only against the
throwaway copy from scripts/rag_sandbox.py and leaves the demonstration data alone:
  $env:DATABASE_URL = 'postgresql+psycopg://sandbox@127.0.0.1:5499/rootcause'; $env:RAG_SANDBOX = '1'
The model uses every core, and this needs no running services.
"""
import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

if os.environ.get("RAG_SANDBOX") != "1" or ":5499/" not in os.environ.get("DATABASE_URL", ""):
    sys.exit("Refusing to run outside the sandbox. See the instructions at the top of this script.")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import SessionLocal, session_scope  # noqa: E402
from app.diagnosis.pipeline import ANALYSIS_VERSIONS, _retrieval_query, run_analysis  # noqa: E402
from app.diagnosis.rules import run_rules  # noqa: E402
from app.llm.client import OllamaClient  # noqa: E402
from app.models import DiagnosisResult, FaultInjectionRun, Incident, IncidentEvidence  # noqa: E402
from app.rag.service import retrieve, section_fit  # noqa: E402
from app.services.evaluation import retrieval_score, summarise, sync_scores  # noqa: E402

DEFAULT_BATCH = "cc1e01d4-7ce6-4a0a-93af-6b2cd0d5c715"  # The 10 incidents in EVALUATION_REPORT.md.
BASELINE_VERSION = "v2-rules-rank"
VERSION = ANALYSIS_VERSIONS["combined"]
FOLDER = ROOT / "reports" / "evaluations"


def fault_runs(db, batch: str) -> list[FaultInjectionRun]:
    return (
        db.query(FaultInjectionRun)
        .filter(FaultInjectionRun.batch_id == batch, FaultInjectionRun.incident_id.isnot(None), FaultInjectionRun.expected_cause.isnot(None))
        .order_by(FaultInjectionRun.injected_at)
        .all()
    )


def find_diagnosis(db, incident_id, model: str, version: str) -> DiagnosisResult | None:
    return db.query(DiagnosisResult).filter_by(incident_id=incident_id, mode="combined", model_name=model, prompt_version=version, status="done").order_by(DiagnosisResult.created_at).first()


def compact(retrieved: list) -> list[dict]:
    return [{"source": item["source"], "heading": item["heading"], "title": item["title"], "score": item["score"]} for item in retrieved]


def live_retrieval(db, incident, evidence, candidates) -> list[dict]:
    return [{"source": c.source, "heading": c.heading, "title": c.title, "score": round(c.score, 3)} for c in retrieve(db, _retrieval_query(incident, evidence, candidates))]


def retrieval_table(batch: str, model: str) -> list[dict]:
    """One row per incident. `evidence_only` leaves out the rules' answer, which shows what retrieval manages without it."""
    rows = []
    with SessionLocal() as db:
        for run in fault_runs(db, batch):
            incident = db.get(Incident, run.incident_id)
            evidence = db.query(IncidentEvidence).filter(IncidentEvidence.incident_id == incident.id).order_by(IncidentEvidence.observed_at).all()
            baseline = find_diagnosis(db, incident.id, model, BASELINE_VERSION)
            variants = {
                "evidence_only": live_retrieval(db, incident, evidence, None),
                "with_rules": live_retrieval(db, incident, evidence, run_rules(evidence, incident.detected_at)),
            }
            if baseline:  # Only one batch was analysed by the earlier version.
                variants["baseline"] = compact((baseline.validator_report or {}).get("retrieved", []))
            rows.append(
                {
                    "scenario": run.scenario, "expected": run.expected_cause, "incident_id": str(incident.id),
                    "variants": {name: {"retrieved": items, "score": retrieval_score(run.expected_cause, items)} for name, items in variants.items()},
                }
            )
    return rows


def totals(rows: list[dict], variant: str) -> dict | None:
    scores = [row["variants"][variant]["score"] for row in rows if variant in row["variants"]]
    if not scores:
        return None
    return {
        "incidents": len(scores),
        "document_at_1": sum(s["document_at_1"] for s in scores),
        "document_at_3": sum(s["document_at_3"] for s in scores),
        "section_at_3": sum(s["section_at_3"] for s in scores),
        "mean_reciprocal_rank": round(sum(s["reciprocal_rank"] for s in scores) / len(scores), 3) if scores else None,
    }


def analyse(batch: str, llm: OllamaClient) -> None:
    """Same steps as the background worker, one committed incident at a time, so an interrupted run resumes."""
    with SessionLocal() as db:
        incidents = [(run.scenario, run.incident_id) for run in fault_runs(db, batch)]
    for scenario, incident_id in incidents:
        with session_scope() as db:
            if find_diagnosis(db, incident_id, llm.model, VERSION):
                print(f"{scenario}: already done", flush=True)
                continue
            diagnosis = DiagnosisResult(incident_id=incident_id, mode="combined", model_name=llm.model, prompt_version=VERSION, status="running")
            db.add(diagnosis)
            db.flush()
            run_analysis(db, diagnosis, llm=llm, retriever=lambda query, session=db: retrieve(session, query), section_check=section_fit)
            report = diagnosis.validator_report or {}
            print(f"{scenario}: llm={diagnosis.llm_status} {diagnosis.duration_ms / 1000:.1f}s prompt_tokens={report.get('prompt_tokens')} output_tokens={report.get('output_tokens')} cited={[c['citation'] for c in report.get('document_citations', [])]} removed={report.get('removed_citations')} error={str(report.get('llm_error') or '')[:90]}", flush=True)


def analysis_rows(batch: str, model: str) -> list[dict]:
    rows = []
    with SessionLocal() as db:
        for run in fault_runs(db, batch):
            diagnosis = find_diagnosis(db, run.incident_id, model, VERSION)
            if diagnosis is None:
                continue
            report = diagnosis.validator_report or {}
            ranked = sorted(diagnosis.hypotheses, key=lambda h: h.rank)
            rows.append(
                {
                    "scenario": run.scenario, "expected": run.expected_cause, "diagnosis_id": str(diagnosis.id), "llm_status": diagnosis.llm_status,
                    "top_cause": ranked[0].cause_category if ranked else None, "seconds": round((diagnosis.duration_ms or 0) / 1000, 1),
                    "prompt_tokens": report.get("prompt_tokens"), "output_tokens": report.get("output_tokens"), "llm_error": report.get("llm_error"),
                    "retrieval_query": report.get("retrieval_query"), "retrieved": report.get("retrieved", []), "document_citations": report.get("document_citations", []),
                    "rejected_documents": report.get("rejected_documents", []), "removed_citations": report.get("removed_citations", []),
                }
            )
    return rows


def share(part, whole) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "n/a"


def percent(value) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def write_report(batch: str, model: str, table: list[dict]) -> None:
    with session_scope() as db:
        sync_scores(db)
        summary = summarise(db, batch)
    rows = analysis_rows(batch, model)
    labels = {"baseline": f"Before ({BASELINE_VERSION}), as saved", "evidence_only": "After, evidence only (rules' answer hidden)", "with_rules": f"After ({VERSION}), as used in combined mode"}
    stem = "rag_evaluation" if batch == DEFAULT_BATCH else f"rag_evaluation_{batch[:8]}"
    (FOLDER / f"{stem}.json").write_text(json.dumps({"batch": batch, "model": model, "retrieval": {k: totals(table, k) for k in labels}, "retrieval_by_incident": table, "modes": summary["modes"], "analyses": rows}, indent=2), encoding="utf-8")

    lines = [
        "# RAG evaluation", "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `scripts/evaluate_rag.py` from stored rows. Batch `{batch[:8]}`, model `{model}`, {len(table)} saved incidents, one per scenario.", "",
        "Retrieval and citations are scored separately. Root-cause ranking still comes from the rules, so neither score says anything about top-1 accuracy.", "",
        "## Retrieval accuracy", "",
        "Did the search find the guide a person would pick for the known cause? No model is involved.", "",
        "| Query | Right guide first | Right guide in top 3 | Right section in top 3 | Mean reciprocal rank |", "|---|---|---|---|---|",
    ]
    for key, label in labels.items():
        total = totals(table, key)
        if total is None:
            continue
        lines.append(f"| {label} | {share(total['document_at_1'], total['incidents'])} | {share(total['document_at_3'], total['incidents'])} | {share(total['section_at_3'], total['incidents'])} | {total['mean_reciprocal_rank']} |")
    lines += ["", "### By incident", "", "| Scenario | Expected | Before: first result | After, evidence only: first result | After, with rules: first result | Right guide in top 3 (before / evidence only / with rules) |", "|---|---|---|---|---|---|"]

    def first(row: dict, key: str) -> str:
        if key not in row["variants"]:
            return "not run"
        items = row["variants"][key]["retrieved"]
        return f"{items[0]['title']} > {items[0]['heading']}" if items else "nothing"

    def tick(row: dict, key: str) -> str:
        if key not in row["variants"]:
            return "not run"
        return "yes" if row["variants"][key]["score"]["document_at_3"] else "no"

    for row in table:
        lines.append(f"| {row['scenario']} | {row['expected']} | {first(row, 'baseline')} | {first(row, 'evidence_only')} | {first(row, 'with_rules')} | {tick(row, 'baseline')} / {tick(row, 'evidence_only')} / {tick(row, 'with_rules')} |")

    lines += [
        "", "## Citation accuracy", "",
        "What the model did with the retrieved sections. Only the model's own citations count, not evidence the rules attached.", "",
        "| Version | Analyses | Model answered | Model failed (fell back to rules) | Analyses keeping a citation | Guides cited | Valid (retrieved section) | Rejected, section doesn't fit the cause | **Relevance: right guide for the cause, of those kept** | Right guide for the incident, of those cited | Right section for the incident | Evidence citations valid | Mean analysis time |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for mode in summary["modes"]:
        cited = mode["citations"]
        if not cited or not mode["model"].startswith(model):
            continue
        answered = mode["analysed"] - mode["llm_failed"]
        lines.append(
            f"| {mode['model'].split(' ', 1)[-1]} | {cited['analyses']} | {answered} | {mode['llm_failed']} | {share(cited['analyses_citing_a_document'], cited['analyses'])} | {cited['documents_cited']} "
            f"| {share(cited['documents_valid'], cited['documents_cited'])} | {cited['rejected_for_cause']} | {share(cited['documents_fit_claim'], cited['documents_kept'])} | {share(cited['documents_relevant'], cited['documents_cited'])} | {share(cited['sections_relevant'], cited['documents_cited'])} "
            f"| {percent(cited['evidence_citation_validity'])} | {mode['mean_analysis_seconds']} s |"
        )
    positions: dict[str, int] = {}
    for row in rows:
        for citation in row["document_citations"]:
            positions[citation["citation"]] = positions.get(citation["citation"], 0) + 1
    shown = sum(len(row["retrieved"]) for row in rows)
    lines += ["", f"Citations by result position, in the newest version: {', '.join(f'{key}: {positions.get(key, 0)}' for key in ('D1', 'D2', 'D3'))}. {shown} sections were shown to the model across {len(rows)} analyses. Citing only the first results would mean the model is following position, not reading for relevance."]
    lines += ["", "### What the model cited", "", "| Scenario | Model | Prompt / output tokens | Time | Top cause | Retrieved | Cited, with the cause it was cited for | Rejected |", "|---|---|---|---|---|---|---|---|"]
    for row in rows:
        retrieved = "<br>".join(f"{r['citation']} {r['title']} > {r['heading']}" for r in row["retrieved"]) or "nothing"
        cited = "<br>".join(f"{c['citation']} {c['title']} > {c['heading']} (for {c['cause']})" for c in row["document_citations"]) or "none"
        rejected = ", ".join(row["removed_citations"]) or "none"
        lines.append(f"| {row['scenario']} | {row['llm_status']} | {row['prompt_tokens']} / {row['output_tokens']} | {row['seconds']} s | {row['top_cause']} | {retrieved} | {cited} | {rejected} |")
    lines += [
        "", "## How to read this", "",
        "- Ten incidents, one per scenario, from one laptop. Treat these as counts, not general accuracy figures.",
        "- The retrieval changes were adjusted while looking at batch `cc1e01d4`, so its \"after\" retrieval figures are optimistic for unseen failures. Batch `05dca1f7` was held back from tuning, but it repeats the same 10 fault scenarios with different saved evidence, so it is not a test on new kinds of failure.",
        "- `citation_experiment.md` shows relevance falling when the same sections are shown in reverse order: the model cites by position, so its relevance mostly reflects retrieval order.",
        "- These rows were written to a throwaway database copy, not to the demonstration data.",
        "- \"After, with rules\" puts the rule engine's answer in the query, and the rules are correct on all 10 of these incidents. Where the rules are wrong, retrieval would follow them. \"Evidence only\" is the fairer measure of the search itself.",
        "- In the new version the output schema limits IDs to those shown to the model, so \"valid\" is close to guaranteed by construction and says little.",
        "- \"Right guide for the cause it was cited for\" is the meaningful citation score. \"Right guide for the incident\" counts a guide as right even if the model used it to support an unrelated cause, and it rises whenever retrieval improves, whatever the model does.",
        "- The section targets accept several sections where a guide's sections all help, so the section columns are a lenient test and may match the guide columns.",
        "- The right guide for each cause is a fixed hand-written mapping (`RELEVANT_DOCUMENTS` in `backend/app/services/evaluation.py`), written by the same author as the guides.",
        "- Older results did not record how many evidence citations the model made, so their evidence validity shows n/a.",
    ]
    (FOLDER / "rag_evaluation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(FOLDER / "rag_evaluation.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", default=DEFAULT_BATCH)
    parser.add_argument("--retrieval-only", action="store_true")
    arguments = parser.parse_args()
    client = OllamaClient()
    incidents = retrieval_table(arguments.batch, client.model)
    print(json.dumps({key: totals(incidents, key) for key in ("baseline", "evidence_only", "with_rules")}, indent=1), flush=True)
    if not arguments.retrieval_only:
        if not client.is_available():
            sys.exit("Ollama is not running. Start it with .\\scripts\\ollama.ps1 start")
        analyse(arguments.batch, client)
        write_report(arguments.batch, client.model, incidents)
