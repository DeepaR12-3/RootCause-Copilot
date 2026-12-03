"""Scoring. Every metric here is calculated from stored experiment rows; none is typed in."""
import re
import statistics

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.diagnosis.validator import REJECTED_FOR_CAUSE
from app.models import DiagnosisResult, EvaluationRun, FaultInjectionRun, RootCauseHypothesis

# Which guide answers each cause, and which sections when one guide covers several topics. Fixed by
# hand from the guides' content, so a retrieval or citation score means "found the guide a person would pick".
RELEVANT_DOCUMENTS = {
    "pod_terminated": ("pod-termination.md", None),
    "app_crash": ("crashloopbackoff.md", None),
    "memory_exhaustion": ("oomkilled.md", None),
    "cpu_saturation": ("cpu-saturation.md", None),
    "host_resource_pressure": ("cpu-saturation.md", None),
    "db_unavailable": ("database-connections.md", None),
    "network_latency": ("network-latency-and-loss.md", {"Latency", "How to investigate", "Resolution"}),
    "packet_loss": ("network-latency-and-loss.md", {"Packet loss", "How to investigate", "Resolution"}),
    "invalid_config": ("configuration-errors.md", None),
    "application_error": ("http-500-errors.md", None),
    "readiness_failure": ("probes-and-readiness.md", {"Readiness failures", "How to investigate", "Resolution"}),
    "dependency_failure": ("investigation-method.md", {"Follow the dependency chain"}),
    "image_pull_failure": ("image-pull-and-scheduling.md", {"ImagePullBackOff"}),
    "scheduling_failure": ("image-pull-and-scheduling.md", {"Pending and FailedScheduling"}),
    "rollout_failure": ("image-pull-and-scheduling.md", {"Rollout failures"}),
}


def _is_relevant_document(expected_cause: str | None, source: str | None) -> bool:
    gold = RELEVANT_DOCUMENTS.get(expected_cause)
    return bool(gold and source and source.replace("\\", "/").rsplit("/", 1)[-1] == gold[0])


def _is_relevant_section(expected_cause: str | None, source: str | None, heading: str | None) -> bool:
    if not _is_relevant_document(expected_cause, source):
        return False
    sections = RELEVANT_DOCUMENTS[expected_cause][1]
    return sections is None or heading in sections


def retrieval_score(expected_cause: str | None, retrieved: list[dict]) -> dict | None:
    """How well retrieval did, whatever the model later did with it. None if nothing can be scored."""
    if expected_cause not in RELEVANT_DOCUMENTS:
        return None
    hits = [_is_relevant_document(expected_cause, r.get("source")) for r in retrieved]
    return {
        "document_at_1": bool(hits[:1]) and hits[0],
        "document_at_3": any(hits[:3]),
        "section_at_3": any(_is_relevant_section(expected_cause, r.get("source"), r.get("heading")) for r in retrieved[:3]),
        "reciprocal_rank": 1 / (hits.index(True) + 1) if True in hits else 0.0,
    }


def _retrieval_summary(pairs: list[tuple[str | None, dict]]) -> dict | None:
    """Failed retrieval and empty results count as misses."""
    scores = [score for score in (retrieval_score(expected, report.get("retrieved") or []) for expected, report in pairs) if score]
    if not scores:
        return None
    return {
        "scored": len(scores),
        "document_at_1": sum(s["document_at_1"] for s in scores),
        "document_at_3": sum(s["document_at_3"] for s in scores),
        "section_at_3": sum(s["section_at_3"] for s in scores),
        "mean_reciprocal_rank": _mean([s["reciprocal_rank"] for s in scores]),
    }


def _citation_summary(pairs: list[tuple[str | None, DiagnosisResult]]) -> dict | None:
    """Rated apart from retrieval: a model can cite badly from good results, or honestly from poor ones.
    Evidence attached by the rules isn't counted, because only the model's own citations are in doubt."""
    if not pairs:
        return None
    totals = {"analyses": len(pairs), "analyses_citing_a_document": 0, "documents_cited": 0, "documents_kept": 0, "documents_valid": 0, "rejected_for_cause": 0, "documents_relevant": 0, "sections_relevant": 0, "documents_fit_claim": 0, "evidence_cited": 0, "evidence_valid": 0}
    evidence_known = False
    for expected, diagnosis in pairs:
        report = diagnosis.validator_report or {}
        removed = report.get("removed_citations", [])
        rejected = report.get("rejected_documents")
        rejected_documents = len(rejected) if rejected is not None else sum(1 for token in removed if str(token).startswith("D"))
        claims = [(h.cause_category, c.chunk) for h in diagnosis.hypotheses for c in h.citations if c.relation == "references" and c.chunk]
        accepted = [chunk for _, chunk in claims]
        # The strictest test: is this the right guide for the cause the model cited it for?
        totals["documents_fit_claim"] += sum(_is_relevant_document(cause, chunk.document.source) for cause, chunk in claims)
        totals["analyses_citing_a_document"] += int(bool(accepted))
        totals["rejected_for_cause"] += sum(1 for item in rejected or [] if item.get("reason") == REJECTED_FOR_CAUSE)
        totals["documents_cited"] += len(accepted) + rejected_documents
        totals["documents_kept"] += len(accepted)
        # Rejected at the cause check, or unable to reach it, but still a section that was really retrieved.
        totals["documents_valid"] += len(accepted) + sum(1 for item in rejected or [] if "cause" in item)
        totals["documents_relevant"] += sum(_is_relevant_document(expected, c.document.source) for c in accepted)
        totals["sections_relevant"] += sum(_is_relevant_section(expected, c.document.source, c.heading) for c in accepted)
        if "evidence_citations" in report:  # Results from before this count was kept can't be scored for evidence.
            evidence_known = True
            totals["evidence_cited"] += report["evidence_citations"] + len(removed) - rejected_documents
            totals["evidence_valid"] += report["evidence_citations"]

    def share(part: str, whole: str) -> float | None:
        return round(totals[part] / totals[whole], 3) if totals[whole] else None

    return {
        **totals,
        "document_citation_validity": share("documents_valid", "documents_cited"),
        "document_citation_accuracy": share("documents_relevant", "documents_cited"),
        "section_citation_accuracy": share("sections_relevant", "documents_cited"),
        "citation_fits_claim": share("documents_fit_claim", "documents_cited"),
        "kept_citation_fits_claim": share("documents_fit_claim", "documents_kept"),
        "document_citation_coverage": share("analyses_citing_a_document", "analyses"),
        "evidence_citation_validity": share("evidence_valid", "evidence_cited") if evidence_known else None,
    }


def _relevance(scenario_id: str, hypothesis: RootCauseHypothesis | None) -> float | None:
    """Share of the top hypothesis's supporting evidence that matches what this fault should produce."""
    from app.services.faultlab import SCENARIOS

    scenario = SCENARIOS.get(scenario_id)
    if hypothesis is None or scenario is None or not scenario.relevant:
        return None
    cited = [c.evidence for c in hypothesis.citations if c.relation == "supports" and c.evidence is not None]
    if not cited:
        return 0.0
    patterns = [re.compile(p, re.IGNORECASE) for p in scenario.relevant]
    relevant = sum(1 for e in cited if any(p.search(f"{e.description}\n{e.content}") for p in patterns))
    return relevant / len(cited)


def sync_scores(db: Session) -> int:
    """Create an evaluation row for each finished diagnosis of each experiment that doesn't have one."""
    created = 0
    runs = db.query(FaultInjectionRun).filter(FaultInjectionRun.incident_id.isnot(None), FaultInjectionRun.expected_cause.isnot(None)).all()
    for run in runs:
        diagnoses = db.query(DiagnosisResult).filter(DiagnosisResult.incident_id == run.incident_id, DiagnosisResult.status == "done").all()
        for diagnosis in diagnoses:
            # Includes the version, so results from an earlier design stay on their own row.
            model = " ".join(filter(None, (diagnosis.model_name, diagnosis.prompt_version)))
            exists = db.query(EvaluationRun).filter_by(fault_run_id=run.id, mode=diagnosis.mode, model_name=model).first()
            if exists:
                continue
            ranked = sorted(diagnosis.hypotheses, key=lambda h: h.rank)
            causes = [h.cause_category for h in ranked]
            row = EvaluationRun(
                batch_id=run.batch_id,
                fault_run_id=run.id,
                diagnosis_id=diagnosis.id,
                mode=diagnosis.mode,
                model_name=model,
                expected_cause=run.expected_cause,
                predicted_causes=causes,
                top1_correct=bool(causes) and causes[0] == run.expected_cause,
                top3_correct=run.expected_cause in causes[:3],
                evidence_relevance=_relevance(run.scenario, ranked[0] if ranked else None),
                detection_delay_s=(run.detected_at - run.injected_at).total_seconds() if run.detected_at else None,
                diagnosis_time_s=(diagnosis.duration_ms or 0) / 1000,
            )
            # The Evaluation page calls two scoring endpoints at once, so another request can get there first.
            try:
                with db.begin_nested():
                    db.add(row)
                created += 1
            except IntegrityError:
                pass
    db.flush()
    return created


def _mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 3) if values else None


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 3) if values else None


def summarise(db: Session, batch_id=None) -> dict:
    """Accuracy counts every injected fault in the denominator, so a missed detection counts as wrong."""
    runs_query = db.query(FaultInjectionRun)
    if batch_id:
        runs_query = runs_query.filter(FaultInjectionRun.batch_id == batch_id)
    runs = runs_query.all()
    fault_runs = [r for r in runs if r.expected_cause is not None and r.status in ("detected", "missed")]
    controls = [r for r in runs if r.expected_cause is None and r.status in ("clean", "false_positive")]
    detected = [r for r in fault_runs if r.status == "detected"]
    run_ids = {r.id for r in fault_runs}
    rows = [row for row in db.query(EvaluationRun).all() if row.fault_run_id in run_ids]

    modes = []
    for key in sorted({(row.mode, row.model_name) for row in rows}):
        group = [row for row in rows if (row.mode, row.model_name) == key]
        top1 = sum(1 for row in group if row.top1_correct)
        top3 = sum(1 for row in group if row.top3_correct)
        delays = [row.detection_delay_s for row in group if row.detection_delay_s is not None]
        analysis = [row.diagnosis_time_s for row in group if row.diagnosis_time_s is not None]
        relevance = [row.evidence_relevance for row in group if row.evidence_relevance is not None]
        diagnoses = [db.get(DiagnosisResult, row.diagnosis_id) for row in group if row.diagnosis_id]
        expected = {row.diagnosis_id: row.expected_cause for row in group}
        # Only combined mode retrieves. Results older than recording retrieval have nothing to score.
        with_retrieval = [(expected[d.id], d) for d in diagnoses if d.mode == "combined" and "retrieved" in (d.validator_report or {})]
        modes.append(
            {
                "mode": key[0],
                "model": key[1] or None,
                "analysed": len(group),
                "injected": len(fault_runs),
                "top1_correct": top1,
                "top3_correct": top3,
                "undetermined": sum(1 for d in diagnoses if d.undetermined),
                "llm_failed": sum(1 for d in diagnoses if d.llm_status == "failed"),
                "llm_no_valid_hypotheses": sum(1 for d in diagnoses if d.llm_status == "no_valid_hypotheses"),
                "citations_removed": sum(len((d.validator_report or {}).get("removed_citations", [])) for d in diagnoses),
                "retrieval": _retrieval_summary([(cause, d.validator_report) for cause, d in with_retrieval]),
                "citations": _citation_summary(with_retrieval),
                "top1_accuracy": round(top1 / len(group), 3) if group else None,
                "top3_accuracy": round(top3 / len(group), 3) if group else None,
                "top1_accuracy_all_injected": round(top1 / len(fault_runs), 3) if fault_runs else None,
                "mean_evidence_relevance": _mean(relevance),
                "mean_analysis_seconds": _mean(analysis),
                "mean_time_to_diagnosis_seconds": _mean([a + d for a, d in zip(analysis, delays, strict=False)]),
            }
        )

    per_scenario = []
    for scenario in sorted({r.scenario for r in fault_runs}):
        group = [r for r in fault_runs if r.scenario == scenario]
        ids = {r.id for r in group}
        results = {}
        for row in rows:
            if row.fault_run_id in ids:
                label = f"{row.mode} ({row.model_name})" if row.model_name else row.mode
                entry = results.setdefault(label, {"top1": 0, "top3": 0, "analysed": 0})
                entry["analysed"] += 1
                entry["top1"] += int(bool(row.top1_correct))
                entry["top3"] += int(bool(row.top3_correct))
        per_scenario.append(
            {
                "scenario": scenario,
                "injected": len(group),
                "detected": sum(1 for r in group if r.status == "detected"),
                "modes": results,
            }
        )

    delays = [(r.detected_at - r.injected_at).total_seconds() for r in detected]
    false_positives = sum(1 for r in controls if r.status == "false_positive")
    return {
        "runtimes": sorted({r.runtime for r in runs}),
        "fault_runs": len(fault_runs),
        "detected": len(detected),
        "missed": len(fault_runs) - len(detected),
        "invalid_or_failed": sum(1 for r in runs if r.status in ("invalid", "failed")),
        "mean_detection_delay_seconds": _mean(delays),
        "median_detection_delay_seconds": _median(delays),
        "control_runs": len(controls),
        "false_positives": false_positives,
        "false_positive_rate": round(false_positives / len(controls), 3) if controls else None,
        "controls": {
            name: {"runs": sum(1 for r in controls if r.scenario == name), "false_positives": sum(1 for r in controls if r.scenario == name and r.status == "false_positive")}
            for name in sorted({r.scenario for r in controls})
        },
        "modes": modes,
        "per_scenario": per_scenario,
    }
