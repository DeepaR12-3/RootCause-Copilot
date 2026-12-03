"""Checks model output against what really exists. The model is never trusted to cite honestly:
a hypothesis without at least one real evidence citation is removed, and a document citation
counts only if it resolves to a section retrieved for this analysis and that section fits the
cause it was cited for. An ID existing is not enough."""
import re
from dataclasses import dataclass, field

from app.diagnosis.taxonomy import CAUSES

CITATION_TOKEN = re.compile(r"\b([ED]\d+)\b")
DOCUMENT_CITATION = re.compile(r"^\[?(D\d+)\b\]?[\s:,-]*(.*)$", re.DOTALL)
SHORT_DOCUMENT_ID = re.compile(r"\[?doc ([0-9a-f]{8})\]?\s*", re.IGNORECASE)
REJECTED_FOR_CAUSE = "section does not fit the cited cause"
PERCENT = re.compile(r"\b\d{1,3}(\.\d+)?\s?%\s*(confiden|probab|likel|sure|certain)", re.IGNORECASE)


@dataclass
class ValidatedHypothesis:
    cause: str
    explanation: str
    evidence_ids: list[str]
    conflicting_ids: list[str]
    document_ids: list[str]


@dataclass
class ValidationReport:
    hypotheses: list[ValidatedHypothesis] = field(default_factory=list)
    undetermined: bool = False
    removed_citations: list[str] = field(default_factory=list)
    removed_hypotheses: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    evidence_citations: int = 0
    document_citations: list[dict] = field(default_factory=list)
    rejected_documents: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "removed_citations": self.removed_citations,
            "removed_hypotheses": self.removed_hypotheses,
            "notes": self.notes,
            "accepted": len(self.hypotheses),
            "evidence_citations": self.evidence_citations,
            "document_citations": self.document_citations,
            "rejected_documents": self.rejected_documents,
        }


def _keep_known(values, known: dict, removed: list[str]) -> list[str]:
    kept = []
    for value in values or []:
        token = str(value).strip()
        # Models often write "E1: Pod payment ...". The ID is the citation; the text adds nothing we trust.
        match = re.match(r"^([ED]\d+)\b", token)
        token = match.group(1) if match else token
        if token in known:
            if token not in kept:
                kept.append(token)
        else:
            removed.append(token)
    return kept


def _normalise(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _names_something_else(chunk, claim: str) -> bool:
    """A model may repeat the label it was shown. If the label doesn't match this ID, it isn't citing what it read."""
    match = SHORT_DOCUMENT_ID.match(claim)
    if match:
        if not str(getattr(chunk, "document_id", "")).lower().startswith(match.group(1).lower()):
            return True
        claim = claim[match.end():]
    if ">" not in claim:
        return False  # Free text after the ID adds nothing we trust, but doesn't contradict it either.
    title, heading = (_normalise(part) for part in claim.split(">", 1))
    return title != _normalise(getattr(chunk, "title", "")) or heading.rstrip(":") != _normalise(getattr(chunk, "heading", ""))


def _resolve_document(value, documents_map: dict) -> tuple[str | None, str | None]:
    """Return (ID, None) if the value identifies a retrieved section, otherwise (None, why not)."""
    text = str(value).strip()
    match = DOCUMENT_CITATION.match(text)
    if match:
        key, claim = match.groups()
        if key not in documents_map:
            return None, "not retrieved for this analysis"
        return (None, "names a different document or section") if _names_something_else(documents_map[key], claim) else (key, None)
    # The model named a section instead of giving its ID. Only an exact, unambiguous label counts.
    wanted = _normalise(SHORT_DOCUMENT_ID.sub("", text))
    matches = [
        key for key, chunk in documents_map.items()
        if wanted and wanted in (_normalise(getattr(chunk, "title", "")), f"{_normalise(getattr(chunk, 'title', ''))} > {_normalise(getattr(chunk, 'heading', ''))}")
    ]
    if len(matches) == 1:
        return matches[0], None
    return None, "ambiguous section name" if matches else "not retrieved for this analysis"


def _keep_documents(values, documents_map: dict, report: ValidationReport) -> list[str]:
    kept = []
    for value in values or []:
        key, reason = _resolve_document(value, documents_map)
        if key is None:
            token = str(value).strip()[:60]
            report.removed_citations.append(token)
            report.rejected_documents.append({"citation": token, "reason": reason})
        elif key not in kept:
            kept.append(key)
    return kept


def _fitting_documents(keys: list[str], cause: str, documents_map: dict, fit_check, report: ValidationReport) -> list[str]:
    """Without a working check nothing is shown, because an unchecked citation looks the same as a checked one."""
    if fit_check is None:
        return keys
    kept = []
    for key in keys:
        try:
            if fit_check(cause, documents_map[key]):
                kept.append(key)
            else:
                report.removed_citations.append(key)
                report.rejected_documents.append({"citation": key, "reason": REJECTED_FOR_CAUSE, "cause": cause})
        except Exception as exc:
            report.removed_citations.append(key)
            report.rejected_documents.append({"citation": key, "reason": f"could not be checked: {exc}"[:120], "cause": cause})
    return kept


def _citation_record(key: str, chunk, cause: str) -> dict:
    return {
        "citation": key, "cause": cause, "chunk_id": getattr(chunk, "chunk_id", None), "document_id": getattr(chunk, "document_id", None),
        "title": getattr(chunk, "title", None), "heading": getattr(chunk, "heading", None), "source": getattr(chunk, "source", None),
    }


def validate_llm_output(data: dict, evidence_map: dict, documents_map: dict, fit_check=None) -> ValidationReport:
    report = ValidationReport()
    seen_causes = set()
    for item in data.get("hypotheses") or []:
        if not isinstance(item, dict):
            report.removed_hypotheses.append({"reason": "malformed"})
            continue
        cause = item.get("cause")
        if cause not in CAUSES:
            report.removed_hypotheses.append({"cause": cause, "reason": "unknown category"})
            continue
        if cause in seen_causes:
            continue
        evidence_ids = _keep_known(item.get("evidence"), evidence_map, report.removed_citations)
        conflicting = _keep_known(item.get("conflicting"), evidence_map, report.removed_citations)
        documents = _keep_documents(item.get("documents"), documents_map, report)
        if not evidence_ids:
            report.removed_hypotheses.append({"cause": cause, "reason": "no valid evidence citation"})
            continue
        explanation = str(item.get("explanation") or "").strip()
        # IDs mentioned in the prose must exist too; otherwise the reader sees a fake reference.
        for token in CITATION_TOKEN.findall(explanation):
            if token not in evidence_map and token not in documents_map:
                report.removed_citations.append(token)
                if token.startswith("D"):
                    report.rejected_documents.append({"citation": token, "reason": "not retrieved for this analysis"})
                explanation = re.sub(rf"\b{token}\b", "[unverified reference removed]", explanation)
            elif token in documents_map and token not in documents:
                documents.append(token)  # Named in the prose, so the reader should see which section it means.
        if PERCENT.search(explanation):
            report.notes.append("Removed a confidence percentage from the model's explanation")
            explanation = PERCENT.sub("[uncalibrated value removed]", explanation)
        seen_causes.add(cause)
        documents = _fitting_documents(documents, cause, documents_map, fit_check, report)
        report.evidence_citations += len(evidence_ids) + len(conflicting)
        report.document_citations.extend(_citation_record(key, documents_map[key], cause) for key in documents)
        report.hypotheses.append(ValidatedHypothesis(cause, explanation[:1200], evidence_ids, conflicting, documents))
    report.undetermined = not report.hypotheses
    return report
