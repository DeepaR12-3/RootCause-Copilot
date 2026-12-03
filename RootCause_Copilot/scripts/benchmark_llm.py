"""Measure ONE model on this laptop, over the real frozen evidence of past fault experiments.

  python scripts/benchmark_llm.py llama3.2:1b [--scenarios a,b,c] [--min-free-gb 1.5]

Run once per model, so only one model is ever loaded. Each request uses the model-only prompt, with no
rule candidates or documents, so a correct answer is the model's own. Ollama unloads the model after
each request (keep_alive=0), and this script checks that it did.

Records inference, model-load, prompt and generation time; tokens; memory; validity; errors; full output.
Writes reports/evaluations/llm_benchmark_<model>.json and rebuilds llm_benchmark.md from all model files.
"""
import argparse
import json
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.diagnosis.validator import validate_llm_output  # noqa: E402
from app.llm.client import LLMError, OllamaClient  # noqa: E402
from app.llm.prompts import SYSTEM_PROMPT, build_prompt, rank_evidence, response_schema  # noqa: E402
from app.models import FaultInjectionRun, Incident, IncidentEvidence  # noqa: E402

FOLDER = ROOT / "reports" / "evaluations"
OLLAMA = get_settings().ollama_url


def loaded_models() -> list[str]:
    return [m["name"] for m in httpx.get(f"{OLLAMA}/api/ps", timeout=10).json().get("models", [])]


def wait_until_unloaded(timeout: float = 60) -> tuple[bool, float]:
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if not loaded_models():
            return True, round(time.monotonic() - started, 1)
        time.sleep(1)
    return False, round(time.monotonic() - started, 1)


class MemoryWatch:
    """Samples total Ollama memory and the lowest free system RAM while a request runs."""

    # The model runs in a child process called llama-server, not in ollama.exe itself.
    NAMES = ("ollama", "llama-server")

    def __init__(self) -> None:
        self.peak_ollama = 0
        self.peak_private = 0
        self.lowest_free = psutil.virtual_memory().available
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run)

    def _run(self) -> None:
        while not self._stop.wait(0.5):
            total = private = 0
            for process in psutil.process_iter(["name", "memory_info"]):
                try:
                    info = process.info["memory_info"]
                    if info and any(name in (process.info["name"] or "").lower() for name in self.NAMES):
                        total += info.rss
                        private += getattr(info, "private", 0)
                except psutil.Error:
                    continue
            self.peak_ollama = max(self.peak_ollama, total)
            self.peak_private = max(self.peak_private, private)
            self.lowest_free = min(self.lowest_free, psutil.virtual_memory().available)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join()


def load_cases(scenarios: list[str]) -> list[dict]:
    """Newest stored run of each scenario, reduced to plain data, so the database can stay idle."""
    cases = []
    with SessionLocal() as db:
        for scenario in scenarios:
            run = (
                db.query(FaultInjectionRun)
                .filter(FaultInjectionRun.scenario == scenario, FaultInjectionRun.incident_id.isnot(None))
                .order_by(FaultInjectionRun.injected_at.desc())
                .first()
            )
            if run is None:
                raise SystemExit(f"No stored experiment for scenario {scenario}")
            incident = db.get(Incident, run.incident_id)
            evidence = db.query(IncidentEvidence).filter_by(incident_id=incident.id).all()
            evidence_map = {f"E{i + 1}": item for i, item in enumerate(rank_evidence(evidence, incident.detected_at))}
            cases.append(
                {
                    "scenario": scenario,
                    "expected": run.expected_cause,
                    "incident": incident.title,
                    "prompt": build_prompt(incident.title, evidence_map, {}, None, incident.detected_at),
                    "evidence_map": dict.fromkeys(evidence_map),
                }
            )
    return cases


def benchmark(model: str, cases: list[dict], min_free_gb: float) -> list[dict]:
    client = OllamaClient(model=model)
    rows = []
    for case in cases:
        free = psutil.virtual_memory().available / 1e9
        row = {"model": model, "scenario": case["scenario"], "expected": case["expected"], "incident": case["incident"],
               "at": datetime.now(UTC).isoformat(), "prompt_chars": len(case["prompt"]), "free_ram_before_gb": round(free, 2)}
        if free < min_free_gb:
            row |= {"ok": False, "skipped": True, "error": f"Skipped: {free:.2f} GB free, below the {min_free_gb} GB minimum"}
            rows.append(row)
            print(json.dumps(row), flush=True)
            continue
        if loaded_models():
            raise SystemExit(f"Refusing to continue: another model is loaded: {loaded_models()}")
        started = time.perf_counter()
        with MemoryWatch() as memory:
            try:
                result = client.generate_json(SYSTEM_PROMPT, case["prompt"], response_schema())
                report = validate_llm_output(result.data, case["evidence_map"], {})
                causes = [h.cause for h in report.hypotheses]
                row |= {
                    "ok": True,
                    "total_seconds": round(result.total_seconds, 1),
                    "load_seconds": result.load_seconds,
                    "prompt_seconds": result.prompt_seconds,
                    "generate_seconds": result.generate_seconds,
                    "prompt_tokens": result.prompt_tokens,
                    "output_tokens": result.output_tokens,
                    "generate_tokens_per_second": round(result.output_tokens / result.generate_seconds, 1) if result.output_tokens and result.generate_seconds else None,
                    "model_said_undetermined": bool(result.data.get("undetermined")),
                    "hypotheses_returned": len(result.data.get("hypotheses") or []),
                    "hypotheses_accepted": len(report.hypotheses),
                    "citations_removed": report.removed_citations,
                    "hypotheses_removed": report.removed_hypotheses,
                    "predicted": causes,
                    "top1_correct": bool(causes) and causes[0] == case["expected"],
                    "top3_correct": case["expected"] in causes[:3],
                    "raw_output": result.raw,
                }
            except (LLMError, httpx.HTTPError) as exc:
                payload = getattr(exc, "payload", {})
                row |= {
                    "ok": False,
                    "total_seconds": round(time.perf_counter() - started, 1),
                    "error": str(exc)[:500],
                    "load_seconds": round(payload.get("load_duration", 0) / 1e9, 2) if payload else None,
                    "prompt_tokens": payload.get("prompt_eval_count"),
                    "output_tokens": payload.get("eval_count"),
                    "done_reason": payload.get("done_reason"),
                    "raw_output": payload.get("response"),
                }
        row["peak_ollama_ram_gb"] = round(memory.peak_ollama / 1e9, 2)
        row["peak_ollama_private_gb"] = round(memory.peak_private / 1e9, 2)
        row["lowest_free_ram_gb"] = round(memory.lowest_free / 1e9, 2)
        row["unloaded"], row["unload_wait_seconds"] = wait_until_unloaded()
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "raw_output"}), flush=True)
        if not row["unloaded"]:
            raise SystemExit("Model did not unload; stopping rather than risk two models in memory")
    return rows


def rebuild_report() -> None:
    lines = [
        "# Local LLM benchmark", "",
        "Measured on a ThinkPad T470 (i5-7300U, 2 cores, 8 GB RAM, CPU only) with the backend and sample services stopped.",
        "Each row is one request on real saved evidence, using the model-only prompt: no rule candidates, no documents.",
        "These are small samples, so they show speed and memory reliably but accuracy only roughly.", "",
        "| Model | Scenario | Total | Load | Prompt | Generate | Tokens in/out | Tokens/s | Peak RAM | Lowest free | Accepted/returned | Citations removed | Top-1 | Predicted |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for path in sorted(FOLDER.glob("llm_benchmark_*.json")):
        for r in json.loads(path.read_text(encoding="utf-8")):
            if r.get("ok"):
                lines.append(
                    f"| {r['model']} | {r['scenario']} | {r['total_seconds']} s | {r['load_seconds']} s | {r['prompt_seconds']} s | {r['generate_seconds']} s "
                    f"| {r['prompt_tokens']}/{r['output_tokens']} | {r['generate_tokens_per_second']} | {r['peak_ollama_ram_gb']} GB | {r['lowest_free_ram_gb']} GB "
                    f"| {r['hypotheses_accepted']}/{r['hypotheses_returned']} | {len(r['citations_removed'])} | {'correct' if r['top1_correct'] else 'wrong'} | {', '.join(r['predicted']) or 'none'} |"
                )
            else:
                lines.append(f"| {r['model']} | {r['scenario']} | {r.get('total_seconds', '-')} s | - | - | - | - | - | {r.get('peak_ollama_ram_gb', '-')} GB | {r.get('lowest_free_ram_gb', '-')} GB | - | - | **failed** | {str(r.get('error'))[:90]} |")
    (FOLDER / "llm_benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("--scenarios", default="database_failure,memory_pressure,network_latency")
    parser.add_argument("--min-free-gb", type=float, default=1.5)
    args = parser.parse_args()
    cases = load_cases(args.scenarios.split(","))
    rows = benchmark(args.model, cases, args.min_free_gb)
    FOLDER.mkdir(parents=True, exist_ok=True)
    name = args.model.replace(":", "_").replace(".", "-")
    (FOLDER / f"llm_benchmark_{name}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    rebuild_report()


if __name__ == "__main__":
    main()
