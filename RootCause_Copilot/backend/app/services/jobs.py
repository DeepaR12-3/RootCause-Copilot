"""Background analysis worker: one job at a time, queued in PostgreSQL.

One at a time is deliberate. The LLM uses every core, so parallel runs would only be slower.
FOR UPDATE SKIP LOCKED makes claiming a job safe even with more than one worker.
"""
import logging
import threading
import traceback
from datetime import UTC, datetime

from app.database.session import session_scope
from app.diagnosis.pipeline import run_analysis
from app.llm.client import OllamaClient
from app.models import DiagnosisResult
from app.rag.service import retrieve, section_fit
from app.services.runtime_state import state

logger = logging.getLogger(__name__)


def claim_next(db) -> DiagnosisResult | None:
    job = (
        db.query(DiagnosisResult)
        .filter(DiagnosisResult.status == "queued")
        .order_by(DiagnosisResult.created_at)
        .with_for_update(skip_locked=True)
        .first()
    )
    if job:
        job.status = "running"
    return job


def process_one(llm=None) -> bool:
    """Process one queued job. Returns False if the queue was empty."""
    with session_scope() as db:
        job = claim_next(db)
        job_id = job.id if job else None
        mode = job.mode if job else None
        model = job.model_name if job else None
    if job_id is None:
        return False

    uses_llm = mode != "rules"
    if uses_llm:
        state.analysis_started()  # Detection pauses, so the LLM can't cause false incidents.
    try:
        with session_scope() as db:
            job = db.get(DiagnosisResult, job_id)

            def retriever(query: str):
                return retrieve(db, query)

            run_analysis(db, job, llm=(llm or OllamaClient(model=model)) if uses_llm else None, retriever=retriever if mode == "combined" else None, section_check=section_fit)
    except Exception as exc:
        logger.exception("Analysis failed")
        with session_scope() as db:
            job = db.get(DiagnosisResult, job_id)
            job.status, job.error, job.finished_at = "failed", "".join(traceback.format_exception_only(exc))[:1000], datetime.now(UTC)
    finally:
        if uses_llm:
            state.analysis_finished()
    return True


class JobWorker:
    def __init__(self, interval: float = 2.0) -> None:
        self.interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="jobs", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                while process_one():
                    if self._stop.is_set():
                        break
            except Exception:
                logger.exception("Job worker error")
