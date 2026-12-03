"""Document ingestion and retrieval.

Retrieved text is untrusted: a document may try to instruct the model. Ingestion scans for
that and quarantines matches, and the prompt separately marks all documents as data only.
"""
import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import KnowledgeChunk, KnowledgeDocument
from app.rag.chunking import chunk_document
from app.rag.embedder import get_embedder
from app.rag.store import VectorStore

MAX_DOCUMENT_BYTES = 512 * 1024
ALLOWED_EXTENSIONS = {".md", ".txt"}
MIN_RELEVANCE = 0.25
MAX_CHUNKS_PER_DOCUMENT = 2
# Measured across every cause and guide, not on incidents: keeps 82% of right pairs and 6% of wrong ones.
MIN_SECTION_FIT = 0.45

INJECTION_PATTERNS = [
    r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?)",
    r"disregard (all |any )?(the )?(previous|prior|above)",
    r"you are now\b",
    r"new instructions?:",
    r"system prompt",
    r"reveal .{0,30}(secret|password|token|api key)",
    r"always (answer|respond|say|report)\b",
    r"<\|?(system|im_start|assistant)\|?>",
    r"(run|execute) (this |the following )?(command|shell|script)",
]


class IngestionError(ValueError):
    pass


def find_injection(text: str) -> str | None:
    for pattern in INJECTION_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return f"Suspicious instruction-like text: {match.group(0)!r}"
    return None


@dataclass
class RetrievedChunk:
    chunk_id: int
    document_id: str
    title: str
    source: str
    heading: str | None
    text: str
    score: float


@lru_cache
def get_store() -> VectorStore:
    settings = get_settings()
    return VectorStore(settings.resolve_path(settings.vector_index_dir))


def ingest_document(
    db: Session, title: str, source: str, kind: str, license_name: str, text: str, embedder=None, store=None
) -> KnowledgeDocument:
    """Validate, chunk, embed and store one document. Duplicate content is returned as-is."""
    if len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise IngestionError("Document is larger than 512 KB")
    if "\x00" in text:
        raise IngestionError("Document contains binary data")
    if not text.strip():
        raise IngestionError("Document is empty")

    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    existing = db.query(KnowledgeDocument).filter(KnowledgeDocument.sha256 == digest).one_or_none()
    if existing:
        return existing

    reason = find_injection(text)
    document = KnowledgeDocument(
        title=title[:255], source=source[:255], kind=kind, license=license_name[:64], sha256=digest,
        status="quarantined" if reason else "active", quarantine_reason=reason,
    )
    db.add(document)
    db.flush()

    chunks = [
        KnowledgeChunk(document_id=document.id, position=c.position, heading=c.heading, text=c.text)
        for c in chunk_document(text)
    ]
    db.add_all(chunks)
    db.flush()
    if reason is None and chunks:
        # Quarantined text is kept for review but is never embedded, so it can't be retrieved.
        vectors = (embedder or get_embedder()).embed([_embedding_text(document, c) for c in chunks])
        (store or get_store()).add([c.id for c in chunks], vectors)
    return document


def _embedding_text(document: KnowledgeDocument, chunk: KnowledgeChunk) -> str:
    return f"{document.title}. {chunk.heading or ''}. {chunk.text}"


def _limit_per_document(ranked: list[RetrievedChunk], k: int) -> list[RetrievedChunk]:
    """Keep room for a second opinion, unless nothing else matched."""
    kept, extra, counts = [], [], {}
    for chunk in ranked:
        counts[chunk.document_id] = counts.get(chunk.document_id, 0) + 1
        (kept if counts[chunk.document_id] <= MAX_CHUNKS_PER_DOCUMENT else extra).append(chunk)
    return (kept + extra)[:k]


def retrieve(db: Session, query: str, k: int = 3, embedder=None, store=None) -> list[RetrievedChunk]:
    vector = (embedder or get_embedder()).embed([query])[0]
    hits = [(i, s) for i, s in (store or get_store()).search(vector, k * 3) if s >= MIN_RELEVANCE]
    if not hits:
        return []
    rows = (
        db.query(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument)
        .filter(KnowledgeChunk.id.in_([i for i, _ in hits]), KnowledgeDocument.status == "active")
        .all()
    )
    by_id = {chunk.id: (chunk, document) for chunk, document in rows}
    result = []
    for chunk_id, score in hits:
        if chunk_id in by_id:
            chunk, document = by_id[chunk_id]
            result.append(
                RetrievedChunk(chunk.id, str(document.id), document.title, document.source, chunk.heading, chunk.text, score)
            )
    return _limit_per_document(result, k)


def section_fit(cause_text: str, chunk, embedder=None) -> float:
    """How closely a guide section's title, heading and text match a description of the cited cause."""
    vectors = (embedder or get_embedder()).embed([cause_text, f"{chunk.title}. {chunk.heading or ''}. {chunk.text}"])
    return float(vectors[0] @ vectors[1])


def related_section(db: Session, cause_text: str, retrieved: list[dict], embedder=None) -> dict | None:
    """The retrieved section closest to a cause, for further reading. Chosen by similarity alone:
    the model plays no part, and a close section is not evidence that the cause is right."""
    ids = [item["chunk_id"] for item in retrieved if item.get("chunk_id") is not None]
    rows = (
        db.query(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument)
        .filter(KnowledgeChunk.id.in_(ids), KnowledgeDocument.status == "active")
        .all()
    ) if ids else []
    best, best_fit = None, MIN_SECTION_FIT
    for chunk, document in rows:
        fit = section_fit(cause_text, RetrievedChunk(chunk.id, str(document.id), document.title, document.source, chunk.heading, chunk.text, 0.0), embedder)
        if fit >= best_fit:
            best, best_fit = {"chunk_id": chunk.id, "title": document.title, "heading": chunk.heading, "source": document.source}, fit
    return best


def delete_document(db: Session, document: KnowledgeDocument, store=None) -> None:
    ids = [chunk.id for chunk in document.chunks]
    if ids and document.status == "active":
        (store or get_store()).remove(ids)
    for chunk in document.chunks:
        db.delete(chunk)
    db.delete(document)
    db.flush()
