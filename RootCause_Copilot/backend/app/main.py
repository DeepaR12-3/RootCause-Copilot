"""FastAPI application entry point."""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import text

from app.api import auth, incidents, knowledge, lab, monitoring, remediation
from app.core.config import PROJECT_ROOT, get_settings
from app.core.logging import configure_logging
from app.core.responses import ok, register_error_handlers
from app.core.security import hash_password
from app.database.session import SessionLocal, session_scope
from app.models import User

logger = logging.getLogger(__name__)
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


def seed_admin() -> None:
    """Create the first admin from the environment. Passwords are never in source code."""
    settings = get_settings()
    if not settings.admin_password:
        return
    with session_scope() as db:
        if db.query(User).count() == 0:
            db.add(User(username=settings.admin_username, password_hash=hash_password(settings.admin_password), role="admin"))
            logger.info("Created initial admin user %s", settings.admin_username)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    settings = get_settings()
    seed_admin()
    workers = []
    if settings.jobs_enabled:
        from app.services.jobs import JobWorker

        workers.append(JobWorker())
    if settings.detection_enabled:
        from app.collectors.registry import get_gateway, get_metrics, get_traces
        from app.detection.worker import DetectionLoop, Detector

        workers.append(DetectionLoop(Detector(get_gateway(), get_metrics(), get_traces()), settings.detection_interval_seconds))
    for worker in workers:
        worker.start()
    logger.info("Backend started, runtime=%s", settings.runtime)
    yield
    for worker in workers:
        worker.stop()


app = FastAPI(
    title="RootCause Copilot API",
    description="AI-powered incident investigation and root cause analysis for Kubernetes applications.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
register_error_handlers(app)

API_PREFIX = "/api/v1"
for module in (auth, monitoring, incidents, knowledge, remediation, lab):
    app.include_router(module.router, prefix=API_PREFIX)


@app.get("/health", tags=["health"])
def health() -> dict:
    """Liveness: the process is up."""
    return ok({"status": "ok"})


@app.get("/health/ready", tags=["health"])
def ready() -> dict:
    """Readiness: the database answers."""
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return ok({"status": "ready"})


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str) -> FileResponse:
    """Serve the built dashboard, so demo mode needs no separate Node.js process."""
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    root = FRONTEND_DIST.resolve()
    candidate = (FRONTEND_DIST / path).resolve()
    if path and candidate.is_file() and Path(root) in candidate.parents:
        return FileResponse(candidate)
    index = FRONTEND_DIST / "index.html"
    if not index.exists():
        raise HTTPException(404, "Dashboard not built. Run: npm run build (in frontend/)")
    return FileResponse(index)
