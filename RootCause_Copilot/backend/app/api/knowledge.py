"""Knowledge base management and search."""
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.api.deps import DB, Admin, Engineer, Viewer
from app.core.responses import ok
from app.models import KnowledgeChunk, KnowledgeDocument
from app.rag.service import (
    ALLOWED_EXTENSIONS,
    MAX_DOCUMENT_BYTES,
    IngestionError,
    delete_document,
    get_store,
    ingest_document,
    retrieve,
)
from app.remediation.service import audit
from app.schemas import SearchRequest

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


def _document_dict(document: KnowledgeDocument, chunks: int) -> dict:
    return {
        "id": document.id, "title": document.title, "source": document.source, "kind": document.kind,
        "license": document.license, "status": document.status, "quarantine_reason": document.quarantine_reason,
        "chunks": chunks, "created_at": document.created_at,
    }


@router.get("/documents")
def list_documents(_: Viewer, db: DB) -> dict:
    documents = db.query(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc()).all()
    return ok([_document_dict(d, db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == d.id).count()) for d in documents])


@router.post("/documents", status_code=201)
async def upload_document(
    user: Engineer,
    db: DB,
    file: Annotated[UploadFile, File()],
    license_name: Annotated[str, Form(alias="license", min_length=1, max_length=64)],
    kind: Annotated[str, Form(pattern="^(documentation|incident_report|runbook)$")] = "documentation",
) -> dict:
    name = Path(file.filename or "").name
    if Path(name).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Only .md and .txt files are accepted")
    raw = await file.read(MAX_DOCUMENT_BYTES + 1)
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise HTTPException(413, "Document is larger than 512 KB")
    try:
        text = raw.decode("utf-8")
        document = ingest_document(db, Path(name).stem, f"upload:{name}", kind, license_name, text)
    except (UnicodeDecodeError, IngestionError) as exc:
        raise HTTPException(422, f"Document rejected: {exc}") from exc
    audit(db, user.username, "knowledge.uploaded", str(document.id), {"title": document.title, "status": document.status})
    db.commit()
    return ok(_document_dict(document, db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == document.id).count()))


@router.post("/search")
def search(body: SearchRequest, _: Viewer, db: DB) -> dict:
    return ok(
        [
            {"chunk_id": c.chunk_id, "document_id": c.document_id, "title": c.title, "source": c.source, "heading": c.heading, "text": c.text, "score": round(c.score, 3)}
            for c in retrieve(db, body.query, k=body.k)
        ]
    )


@router.get("/stats")
def stats(_: Viewer, db: DB) -> dict:
    return ok(
        {
            "documents": db.query(KnowledgeDocument).count(),
            "quarantined": db.query(KnowledgeDocument).filter(KnowledgeDocument.status == "quarantined").count(),
            "chunks": db.query(KnowledgeChunk).count(),
            "vectors": get_store().count(),
        }
    )


@router.delete("/documents/{document_id}")
def remove_document(document_id: uuid.UUID, user: Admin, db: DB) -> dict:
    document = db.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(404, "Document not found")
    title = document.title
    delete_document(db, document)
    audit(db, user.username, "knowledge.deleted", str(document_id), {"title": title})
    db.commit()
    return ok({"deleted": True})
