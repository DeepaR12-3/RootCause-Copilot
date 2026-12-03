"""Thresholds editable at runtime from the Settings page; defaults come from the environment."""
from dataclasses import asdict, replace
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.detection.engine import Thresholds
from app.models import AppSetting

KEY = "thresholds"


def _defaults() -> Thresholds:
    s = get_settings()
    return Thresholds(
        cpu_percent=s.threshold_cpu_percent,
        memory_percent=s.threshold_memory_percent,
        error_ratio=s.threshold_error_ratio,
        latency_seconds=s.threshold_latency_seconds,
        restart_delta=s.threshold_restart_delta,
    )


def load_thresholds(db: Session) -> Thresholds:
    row = db.get(AppSetting, KEY)
    return replace(_defaults(), **row.value) if row else _defaults()


def save_thresholds(db: Session, values: dict) -> Thresholds:
    row = db.get(AppSetting, KEY)
    merged = {**asdict(load_thresholds(db)), **values}
    if row:
        row.value, row.updated_at = merged, datetime.now(UTC)
    else:
        db.add(AppSetting(key=KEY, value=merged))
    db.flush()
    return Thresholds(**merged)
