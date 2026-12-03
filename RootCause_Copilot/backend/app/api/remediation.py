"""Remediation approval flow, and the audit log."""
import os
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.api.deps import DB, Admin, Engineer, Viewer
from app.api.incidents import action_dict
from app.collectors.registry import get_control
from app.core.config import PROJECT_ROOT
from app.core.responses import ok
from app.models import AuditLog, RemediationAction
from app.remediation import service
from app.remediation.allowlist import ACTIONS, ActionNotAllowed

router = APIRouter(tags=["remediation"])


def _shop_db_url() -> str:
    url = os.environ.get("SHOP_DB_URL")
    if url:
        return url
    for line in (PROJECT_ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("SHOP_DB_URL="):
            return line.split("=", 1)[1]
    return "postgresql://127.0.0.1:5434/shop"


def _get(db, action_id: uuid.UUID) -> RemediationAction:
    action = db.get(RemediationAction, action_id)
    if action is None:
        raise HTTPException(404, "Action not found")
    return action


@router.get("/remediation/catalog")
def catalog(_: Viewer) -> dict:
    return ok({k: {"risk": v.risk, "disruptive": v.disruptive, "executable": v.executable, "description": v.description} for k, v in ACTIONS.items()})


@router.get("/remediation/actions")
def list_actions(_: Viewer, db: DB, incident_id: uuid.UUID | None = None, status: str | None = None) -> dict:
    query = db.query(RemediationAction)
    if incident_id:
        query = query.filter(RemediationAction.incident_id == incident_id)
    if status:
        query = query.filter(RemediationAction.status == status)
    return ok([action_dict(a) for a in query.order_by(RemediationAction.created_at.desc()).limit(200)])


@router.post("/remediation/actions/{action_id}/dry-run")
def dry_run(action_id: uuid.UUID, user: Engineer, db: DB) -> dict:
    action = _get(db, action_id)
    result = service.dry_run(action)
    service.audit(db, user.username, "remediation.dry_run", action.target, {"action_id": str(action.id)})
    db.commit()
    return ok(result)


@router.post("/remediation/actions/{action_id}/approve")
def approve(action_id: uuid.UUID, user: Engineer, db: DB) -> dict:
    action = _get(db, action_id)
    try:
        service.approve(db, action, user.username, user.id)
    except service.InvalidTransition as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return ok(action_dict(action))


@router.post("/remediation/actions/{action_id}/reject")
def reject(action_id: uuid.UUID, user: Engineer, db: DB) -> dict:
    action = _get(db, action_id)
    try:
        service.reject(db, action, user.username)
    except service.InvalidTransition as exc:
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return ok(action_dict(action))


@router.post("/remediation/actions/{action_id}/execute")
def execute(action_id: uuid.UUID, user: Engineer, db: DB) -> dict:
    action = _get(db, action_id)
    try:
        service.execute(db, action, user.username, get_control(), _shop_db_url())
    except service.InvalidTransition as exc:
        raise HTTPException(409, str(exc)) from exc
    except ActionNotAllowed as exc:
        raise HTTPException(403, str(exc)) from exc
    db.commit()
    return ok(action_dict(action))


@router.get("/audit")
def audit_log(_: Admin, db: DB, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict:
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    return ok([{"id": r.id, "actor": r.actor, "action": r.action, "target": r.target, "details": r.details, "created_at": r.created_at} for r in rows])
