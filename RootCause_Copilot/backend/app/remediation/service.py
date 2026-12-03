"""Human-approved remediation. Every step is written to the audit log."""
import socket
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.models import AuditLog, RemediationAction
from app.remediation.allowlist import ACTIONS, ActionNotAllowed, validate_action


class InvalidTransition(ValueError):
    pass


def audit(db: Session, actor: str, action: str, target: str | None, details: dict | None = None) -> None:
    db.add(AuditLog(actor=actor, action=action, target=target, details=details or {}))
    db.flush()


def propose(db: Session, incident_id, hypothesis_id, action_type: str, target: str, parameters: dict, explanation: str, actor: str) -> RemediationAction:
    clean = validate_action(action_type, target, parameters)
    spec = ACTIONS[action_type]
    action = RemediationAction(
        incident_id=incident_id, hypothesis_id=hypothesis_id, action_type=action_type, target=target,
        parameters=clean, risk=spec.risk, explanation=explanation,
    )
    db.add(action)
    db.flush()
    audit(db, actor, "remediation.proposed", target, {"action_id": str(action.id), "type": action_type})
    return action


def approve(db: Session, action: RemediationAction, username: str, user_id) -> RemediationAction:
    if action.status != "proposed":
        raise InvalidTransition(f"Cannot approve an action in state {action.status}")
    action.status, action.approved_by, action.approved_at = "approved", user_id, datetime.now(UTC)
    audit(db, username, "remediation.approved", action.target, {"action_id": str(action.id), "type": action.action_type})
    db.flush()
    return action


def reject(db: Session, action: RemediationAction, username: str) -> RemediationAction:
    if action.status not in ("proposed", "approved"):
        raise InvalidTransition(f"Cannot reject an action in state {action.status}")
    action.status = "rejected"
    audit(db, username, "remediation.rejected", action.target, {"action_id": str(action.id)})
    db.flush()
    return action


def dry_run(action: RemediationAction) -> dict:
    """Describe what would happen. Changes nothing."""
    spec = ACTIONS[action.action_type]
    return {
        "would_execute": spec.executable,
        "action": action.action_type,
        "target": action.target,
        "parameters": action.parameters,
        "risk": spec.risk,
        "disruptive": spec.disruptive,
        "description": spec.description,
    }


def check_database(database_url: str) -> dict:
    parsed = urlparse(database_url)
    try:
        with socket.create_connection((parsed.hostname, parsed.port or 5432), timeout=2):
            return {"reachable": True, "host": parsed.hostname, "port": parsed.port}
    except OSError as exc:
        return {"reachable": False, "host": parsed.hostname, "port": parsed.port, "error": str(exc)}


def _normalise_result(result):
    if result is None:
        return {}
    if isinstance(result, dict):
        return result
    return {"value": result}


def _verify_recovery(action: RemediationAction, control, result: dict) -> dict:
    if result.get("ok") is False or result.get("error"):
        return {"status": "failed", "message": result.get("error") or "Runtime rejected the action"}
    if action.action_type not in {"restart_deployment", "scale_deployment"}:
        if result.get("reachable") is True:
            return {"status": "verified", "message": "Connectivity check succeeded"}
        if result.get("reachable") is False:
            return {"status": "failed", "message": "Connectivity check failed"}
        return {"status": "pending", "message": "Verification not required for this action"}
    state = None
    status_handler = getattr(control, "status", None) or getattr(control, "health", None)
    if callable(status_handler):
        try:
            state = status_handler(action.target)
        except Exception as exc:
            return {"status": "pending", "message": f"Recovery verification unavailable: {exc}"}
    if not isinstance(state, dict):
        return {"status": "pending", "message": "Recovery verification is unavailable for this runtime"}
    if state.get("healthy") is True or state.get("ready") is True:
        return {"status": "verified", "message": "Recovery verified by the runtime"}
    if state.get("healthy") is False or state.get("ready") is False:
        return {"status": "failed", "message": "Runtime reports the service is still unhealthy"}
    return {"status": "pending", "message": "Recovery verification is still pending"}


def execute(db: Session, action: RemediationAction, username: str, control, shop_db_url: str) -> RemediationAction:
    """Run an approved action. Re-validates, so a tampered database row can't widen the allowlist."""
    if action.status != "approved":
        raise InvalidTransition(f"Action must be approved first (state: {action.status})")
    parameters = validate_action(action.action_type, action.target, action.parameters)
    spec = ACTIONS[action.action_type]
    if not spec.executable:
        raise ActionNotAllowed("This action is advice for a person and cannot be executed")
    audit(db, username, "remediation.execute_started", action.target, {"action_id": str(action.id), "type": action.action_type})
    try:
        if action.action_type == "restart_deployment":
            result = control.restart(action.target)
        elif action.action_type == "scale_deployment":
            result = control.scale(action.target, parameters["replicas"])
        else:
            result = check_database(shop_db_url)
        action.status = "executed"
    except Exception as exc:
        result = {"error": str(exc)}
        action.status = "failed"
    result = _normalise_result(result)
    verification = _verify_recovery(action, control, result)
    if action.status == "failed":
        result["verification"] = verification
    elif verification["status"] == "verified":
        action.status = "verified"
        result["verification"] = verification
    elif verification["status"] == "failed":
        action.status = "failed"
        result["verification"] = verification
    else:
        result["verification"] = verification
    action.result, action.executed_at = result, datetime.now(UTC)
    audit(db, username, f"remediation.{action.status}", action.target, {"action_id": str(action.id), "result": result})
    db.flush()
    return action
