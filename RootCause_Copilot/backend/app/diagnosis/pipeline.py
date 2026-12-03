"""Runs one analysis over an incident's frozen evidence, in one of three modes:

  rules     deterministic rules only
  llm       the local model alone, with evidence but no rules or documents
  combined  rules + retrieved documents + the model, with citations validated

If the model fails or returns nothing usable, combined mode falls back to the rule result
and says so. It never fails silently.
"""
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.collectors.base import dependencies_of
from app.core.config import get_settings
from app.diagnosis.rules import RULES_VERSION, Candidate, run_rules, support_level
from app.diagnosis.taxonomy import CAUSES
from app.diagnosis.validator import validate_llm_output
from app.llm.client import LLMError
from app.llm.prompts import (
    DOCUMENT_PROMPT_VERSION,
    PROMPT_VERSION,
    REVIEW_SYSTEM_PROMPT,
    build_prompt,
    build_review_prompt,
    cause_description,
    document_schema,
    evidence_text,
    pod_is_troubled,
    rank_evidence,
    response_schema,
    review_schema,
    sanitise,
    system_prompt,
)
from app.models import DiagnosisResult, HypothesisCitation, Incident, IncidentEvidence, RootCauseHypothesis
from app.rag.service import MIN_SECTION_FIT
from app.remediation.allowlist import ACTIONS, RECOMMENDATIONS
from app.remediation.service import propose

logger = logging.getLogger(__name__)

# Stored with each result, so results from an earlier design stay separate instead of being mixed in.
ANALYSIS_VERSIONS = {"rules": None, "llm": PROMPT_VERSION, "combined": f"{DOCUMENT_PROMPT_VERSION}-rules-rank"}
MAX_QUERY_CHARS = 800


@dataclass
class Draft:
    cause: str
    title: str
    explanation: str
    supporting: list
    conflicting: list = field(default_factory=list)
    chunks: list = field(default_factory=list)
    origin: str = "rules"
    decisive: bool = False
    citations_only: list = field(default_factory=list)  # The model cited these; they earn no rating.

    def rating(self) -> str:
        """The validator proves a model's citation exists, not that it is relevant, so a model's
        citations can't raise a rating. A claim backed only by the model is always weak."""
        if self.origin == "llm":
            return "weak"
        return support_level(self.supporting, self.conflicting, self.decisive)


def build_facts(evidence: list[IncidentEvidence]) -> list[dict]:
    """Facts are copied from evidence and never written by the model."""
    facts = []
    for item in evidence:
        if item.severity in ("warning", "critical") and item.evidence_type != "source_unavailable":
            facts.append({"text": item.description, "evidence_id": str(item.id), "source": item.source})
    return facts[:15]


def build_inferences(incident: Incident, top: Draft | None) -> list[str]:
    if top is None:
        return []
    inferences = []
    others = [s for s in incident.affected_services if s != incident.service_name]
    if others:
        inferences.append(
            f"{', '.join(others)} showed symptoms at the same time as {incident.service_name}, and they are "
            "connected in the service dependency graph, so these signals were treated as one incident."
        )
    below = dependencies_of(incident.service_name)
    if below:
        inferences.append(f"{incident.service_name} depends on {', '.join(sorted(below))}, so a failure there could cause these symptoms.")
    return inferences


def _rule_drafts(candidates: list[Candidate]) -> list[Draft]:
    return [Draft(c.cause, c.title, c.explanation, c.supporting, c.conflicting, decisive=c.decisive) for c in candidates]


def _failure_signals(incident: Incident, evidence: list) -> list[str]:
    """The readable text of items that show the failure, own service first. Healthy pods, trace counts
    and other services' metrics only match guides about healthy things, so they are left out."""
    signals = []
    for item in rank_evidence(evidence, incident.detected_at):
        if item.evidence_type == "trace_summary":
            continue
        if item.evidence_type == "pod_status" and item.extra and not pod_is_troubled(item, incident.detected_at):
            continue
        if item.evidence_type == "metric_snapshot" and item.service_name != incident.service_name:
            continue
        signals.append((item.service_name != incident.service_name, sanitise(evidence_text(item, incident.detected_at), 160)))
    return list(dict.fromkeys(text for _, text in sorted(signals, key=lambda pair: pair[0])))


def _retrieval_query(incident: Incident, evidence: list, candidates: list[Candidate] | None = None) -> str:
    """Rule candidates go first: the embedder reads only the first 256 tokens."""
    named = [f"{CAUSES.get(c.cause, c.cause)}: {c.title}." for c in (candidates or [])[:2]]
    return " ".join([*named, f"{incident.title}.", *_failure_signals(incident, evidence)])[:MAX_QUERY_CHARS]


def _llm_drafts(incident, evidence, llm, candidates, chunks, section_check=None) -> tuple[list[Draft], dict, str]:
    ranked = rank_evidence(evidence, incident.detected_at)
    evidence_map = {f"E{i + 1}": item for i, item in enumerate(ranked)}
    documents_map = {f"D{i + 1}": chunk for i, chunk in enumerate(chunks)}
    if candidates and documents_map:
        # Reviewing one cause keeps guides off causes the model invents: on saved incidents, most of its
        # poor citations were real sections attached to an unrelated cause of its own.
        top = candidates[0]
        prompt = build_review_prompt(incident.title, top, evidence_map, documents_map, incident.detected_at)
        result = llm.generate_json(REVIEW_SYSTEM_PROMPT, prompt, review_schema(evidence_map, documents_map))
        data = {"hypotheses": [{**result.data, "cause": top.cause}]}
    else:
        prompt = build_prompt(incident.title, evidence_map, documents_map, candidates, incident.detected_at)
        schema = document_schema(evidence_map, documents_map) if documents_map else response_schema()
        result = llm.generate_json(system_prompt(documents_map), prompt, schema)
        data = result.data

    def fits(cause: str, chunk) -> bool:
        if section_check is None:
            raise RuntimeError("no section check configured")
        return section_check(cause_description(cause), chunk) >= MIN_SECTION_FIT

    report = validate_llm_output(data, evidence_map, documents_map, fits)
    drafts = [
        Draft(
            h.cause,
            CAUSES[h.cause],
            h.explanation or CAUSES[h.cause],
            [evidence_map[key] for key in h.evidence_ids],
            [evidence_map[key] for key in h.conflicting_ids],
            [documents_map[key] for key in h.document_ids],
            origin="llm",
        )
        for h in report.hypotheses
    ]
    details = {
        **report.to_dict(),
        "model_said_undetermined": bool(result.data.get("undetermined")),
        "llm_seconds": round(result.total_seconds, 1),
        "prompt_tokens": result.prompt_tokens,
        "output_tokens": result.output_tokens,
    }
    return drafts, details, prompt


def _merge(rule_drafts: list[Draft], llm_drafts: list[Draft]) -> list[Draft]:
    """Rules keep the ranking; the model explains. Measured on 10 real incidents, letting a small
    model reorder the candidates moved the right answer out of first place 3 times and never
    improved one. The model adds its reading, its citations and its documents to a matching
    candidate, and any new idea it has is listed after the rule candidates, as an unverified claim."""
    from_model = {d.cause: d for d in llm_drafts}
    merged = []
    for rule in rule_drafts:
        draft = from_model.pop(rule.cause, None)
        if draft:
            ids = {e.id for e in rule.supporting}
            rule.citations_only = [e for e in draft.supporting if e.id not in ids]
            rule.chunks = draft.chunks
            rule.explanation = f"{rule.explanation} Model's reading: {draft.explanation}"
            rule.origin = "combined"
        merged.append(rule)
    merged.extend(from_model.values())
    return merged


def run_analysis(db: Session, diagnosis: DiagnosisResult, llm=None, retriever=None, section_check=None) -> DiagnosisResult:
    """Fill in a queued DiagnosisResult. Reads frozen evidence; never touches the runtime."""
    started = time.perf_counter()
    incident = db.get(Incident, diagnosis.incident_id)
    evidence = db.query(IncidentEvidence).filter(IncidentEvidence.incident_id == incident.id).order_by(IncidentEvidence.observed_at).all()
    rule_candidates = run_rules(evidence, incident.detected_at) if diagnosis.mode in ("rules", "combined") else []
    rule_drafts = _rule_drafts(rule_candidates)
    drafts: list[Draft] = rule_drafts
    report: dict = {}
    chunks: list = []
    diagnosis.prompt_version = ANALYSIS_VERSIONS[diagnosis.mode]
    if diagnosis.mode == "rules":
        diagnosis.model_name = RULES_VERSION

    if diagnosis.mode in ("llm", "combined"):
        diagnosis.model_name = getattr(llm, "model", None)
        if diagnosis.mode == "combined" and retriever:
            try:
                query = _retrieval_query(incident, evidence, rule_candidates)
                chunks = retriever(query)
                report["retrieval_query"] = query
                # What retrieval really returned, recorded by us and not reported by the model.
                report["retrieved"] = [
                    {"citation": f"D{i + 1}", "chunk_id": c.chunk_id, "document_id": c.document_id, "title": c.title, "source": c.source, "heading": c.heading, "score": round(c.score, 3)}
                    for i, c in enumerate(chunks)
                ]
            except Exception as exc:
                logger.warning("Retrieval failed: %s", exc)
                report["retrieval_error"] = str(exc)
        try:
            if llm is None:
                raise LLMError("No model configured")
            llm_drafts, details, _ = _llm_drafts(
                incident, evidence, llm, rule_candidates if diagnosis.mode == "combined" else None, chunks, section_check
            )
            report.update(details)
            diagnosis.llm_status = "ok" if llm_drafts else "no_valid_hypotheses"
            drafts = _merge(rule_drafts, llm_drafts) if diagnosis.mode == "combined" else llm_drafts
        except LLMError as exc:
            logger.warning("LLM step failed: %s", exc)
            diagnosis.llm_status = "failed"
            report["llm_error"] = str(exc)[:500]
            drafts = rule_drafts if diagnosis.mode == "combined" else []

    _save(db, diagnosis, incident, evidence, drafts, report)
    diagnosis.status = "done"
    diagnosis.finished_at = datetime.now(UTC)
    diagnosis.duration_ms = int((time.perf_counter() - started) * 1000)
    db.flush()
    return diagnosis


def _target_for(cause: str, incident: Incident, draft: Draft) -> str:
    if cause == "db_unavailable":
        return "shop-db"
    services = [e.service_name for e in draft.supporting if e.service_name in ("storefront", "inventory", "payment", "shop-db")]
    if incident.service_name in services:
        return incident.service_name
    return services[0] if services else incident.service_name


def _save(db, diagnosis, incident, evidence, drafts, report) -> None:
    diagnosis.undetermined = not drafts
    diagnosis.validator_report = report
    diagnosis.facts = build_facts(evidence)
    top = drafts[0] if drafts else None
    diagnosis.inferences = build_inferences(incident, top)
    if top and top.origin == "llm":
        diagnosis.summary = f"Unverified suggestion from the model: {top.title}. {top.explanation}"
    elif top:
        diagnosis.summary = f"Most likely cause: {top.title}. {top.explanation}"
    else:
        diagnosis.summary = "The root cause cannot yet be determined from the available evidence."
    for rank, draft in enumerate(drafts[:5], start=1):
        hypothesis = RootCauseHypothesis(
            diagnosis_id=diagnosis.id, rank=rank, cause_category=draft.cause, title=draft.title[:255],
            explanation=draft.explanation, support_level=draft.rating(), origin=draft.origin,
        )
        db.add(hypothesis)
        db.flush()
        for item in [*draft.supporting, *draft.citations_only]:
            db.add(HypothesisCitation(hypothesis_id=hypothesis.id, evidence_id=item.id, relation="supports"))
        for item in draft.conflicting:
            db.add(HypothesisCitation(hypothesis_id=hypothesis.id, evidence_id=item.id, relation="conflicts"))
        for chunk in draft.chunks:
            db.add(HypothesisCitation(hypothesis_id=hypothesis.id, chunk_id=chunk.chunk_id, relation="references"))
        if rank <= 3:
            target = _target_for(draft.cause, incident, draft)
            for action_type, why in RECOMMENDATIONS.get(draft.cause, []):
                replicas = 1 if get_settings().runtime == "local" else 2
                propose(
                    db, incident.id, hypothesis.id, action_type, target,
                    {"replicas": replicas} if action_type == "scale_deployment" and target != "shop-db" else {},
                    f"{ACTIONS[action_type].description}. {why}", f"diagnosis:{diagnosis.mode}",
                )
    db.flush()
