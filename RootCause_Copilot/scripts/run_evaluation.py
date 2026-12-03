"""Run fault experiments through the real API and write a report from the stored results.

  python scripts/run_evaluation.py faults --repeats 3 [--scenarios a,b]   inject faults and wait
  python scripts/run_evaluation.py analyse --modes llm,combined [--limit 2]   model over saved evidence
  python scripts/run_evaluation.py report                                 write reports/evaluations/

Nothing here calculates a score. Every number comes from the API, which reads experiment rows.
"""
import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000/api/v1"


class ApiClient:
    """Status polling must outlive a dropped connection: the experiment runs inside the backend, so a
    network hiccup here says nothing about it. Each request opens a new connection, which avoids reusing
    one the server is closing (uvicorn drops idle connections after 5 s), and transport errors are retried."""

    RETRIES = 6
    RETRY_SECONDS = 5

    def __init__(self, base_url: str, headers: dict, transport=None) -> None:
        self.client = httpx.Client(base_url=base_url, headers=headers, timeout=120, transport=transport, limits=httpx.Limits(max_keepalive_connections=0))

    def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        for attempt in range(1, self.RETRIES + 1):
            try:
                return self.client.request(method, path, **kwargs)
            except httpx.TransportError as exc:
                if attempt == self.RETRIES:
                    raise
                print(f"retry {attempt}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                time.sleep(self.RETRY_SECONDS)
        raise AssertionError("unreachable")

    def get(self, path: str, **kwargs) -> httpx.Response:
        return self._send("GET", path, **kwargs)

    def post(self, path: str, **kwargs) -> httpx.Response:
        # Starting work twice would be worse than failing, so a POST is sent only once.
        return self.client.post(path, **kwargs)


def client() -> ApiClient:
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if "=" in line and not line.startswith("#"))
    response = httpx.post(f"{BASE}/auth/login", data={"username": env.get("ADMIN_USERNAME", "admin"), "password": env["ADMIN_PASSWORD"]}, timeout=30)
    response.raise_for_status()
    return ApiClient(BASE, {"Authorization": f"Bearer {response.json()['access_token']}"})


def run_faults(api: ApiClient, args) -> None:
    scenarios = args.scenarios.split(",") if args.scenarios else [s["id"] for s in api.get("/faults/scenarios").json()["data"]]
    batch = api.post("/faults/run", json={"scenarios": scenarios, "repeats": args.repeats})
    batch.raise_for_status()
    print("batch", batch.json()["data"]["batch_id"], flush=True)
    if args.no_wait:
        return  # The batch runs inside the backend; scripts/watch_experiments.py can follow it.
    last = None
    while True:
        status = api.get("/faults/status").json()["data"]
        line = (status.get("index"), status.get("current"), status.get("phase"))
        if line != last:
            print(*line, flush=True)
            last = line
        if not status.get("running"):
            break
        time.sleep(5)
    for run in api.get("/faults/runs", params={"limit": len(scenarios) * args.repeats}).json()["data"]:
        print(run["scenario"], run["status"], run["detection_delay_s"], flush=True)


def run_analysis(api: ApiClient, args) -> None:
    body = {"modes": args.modes.split(","), "limit_per_scenario": args.limit}
    if args.model:
        body["model"] = args.model
    if args.batch:
        body["batch_id"] = args.batch
    if args.scenarios:
        body["scenarios"] = args.scenarios.split(",")
    queued = api.post("/evaluation/reanalyse", json=body).json()["data"]["queued"]
    print("queued", queued, flush=True)
    last = None
    while True:
        remaining = api.get("/stats/overview").json()["data"]["queued_analyses"]
        if remaining != last and remaining % 5 == 0:
            print("remaining", remaining, flush=True)
            last = remaining
        if remaining == 0:
            return
        time.sleep(20)


def pct(value) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _summary(api: ApiClient, batch: str | None = None) -> dict:
    return api.get("/evaluation/summary", params={"batch_id": batch} if batch else {}).json()["data"]


def _detection_rows(label: str, s: dict) -> list[str]:
    return [f"| {label} | {s['detected']}/{s['fault_runs']} | {s['missed']} | {s['mean_detection_delay_seconds']} s | {s['median_detection_delay_seconds']} s | {s['invalid_or_failed']} |"]


def _optional_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_report(api: ApiClient, args) -> None:
    """Every number comes from the API or from files written by measuring scripts. Nothing is typed in."""
    folder = ROOT / "reports" / "evaluations"
    folder.mkdir(parents=True, exist_ok=True)
    overall = _summary(api)
    current = _summary(api, args.batch) if args.batch else overall
    baseline = _summary(api, args.baseline) if args.baseline else None
    results = api.get("/evaluation/results", params={"limit": 1000}).json()["data"]
    (folder / "results.json").write_text(json.dumps({"overall": overall, "current_batch": current, "baseline_batch": baseline, "results": results}, indent=2), encoding="utf-8")
    lines = [
        "# Evaluation results",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `scripts/run_evaluation.py` from stored experiment rows.",
        "",
        f"**Runtime: {', '.join(overall['runtimes']) or 'none'}.** `local` means real processes and real failures under a supervisor that imitates "
        "Kubernetes. **Nothing here has run on Kubernetes.** Latency and packet loss are injected in the application's HTTP client, not on the network.",
        "",
        "## Detection",
        "",
        "| Batch | Detected | Missed | Mean delay | Median delay | Invalid or failed |",
        "|---|---|---|---|---|---|",
    ]
    if baseline:
        lines += _detection_rows(f"Before the fixes ({args.baseline[:8]})", baseline)
    lines += _detection_rows(f"After the fixes ({args.batch[:8]})" if args.batch else "All", current)
    lines += [
        "",
        "Requiring a soft signal to persist across two polls makes some detections slower. That is the known cost of the false-alarm fix.",
        "",
        "## Diagnosis on saved evidence",
        "",
        "Every mode below analysed the same frozen evidence, from the batch after the fixes, one incident per scenario.",
        "",
        "| Mode | Model and version | Analysed | Top-1 | Top-3 | Undetermined | Model failed | No valid answer | Citations rejected | Evidence relevance | Mean analysis time |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for mode in current["modes"]:
        lines.append(
            f"| {mode['mode']} | {mode['model'] or '-'} | {mode['analysed']} | {mode['top1_correct']}/{mode['analysed']} ({pct(mode['top1_accuracy'])}) "
            f"| {mode['top3_correct']}/{mode['analysed']} ({pct(mode['top3_accuracy'])}) | {mode['undetermined']} | {mode['llm_failed']} | {mode['llm_no_valid_hypotheses']} "
            f"| {mode['citations_removed']} | {pct(mode['mean_evidence_relevance'])} | {mode['mean_analysis_seconds']} s |"
        )
    scored = [mode for mode in current["modes"] if mode.get("retrieval")]
    if scored:
        lines += ["", "## Retrieval and citation accuracy", "", "Scored separately, because a model can cite badly from good results or honestly from poor ones. See `rag_evaluation.md` for the incident-level detail.", ""]
        lines += ["| Model and version | Right guide first | Right guide in top 3 | Right section in top 3 | Mean reciprocal rank | Analyses citing a guide | Guides cited | Valid | Right guide for the cause cited | Right guide for the incident | Right section for the incident | Evidence citations valid |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for mode in scored:
            found, cited = mode["retrieval"], mode["citations"]
            lines.append(
                f"| {mode['model']} | {found['document_at_1']}/{found['scored']} | {found['document_at_3']}/{found['scored']} | {found['section_at_3']}/{found['scored']} | {found['mean_reciprocal_rank']} "
                f"| {cited['analyses_citing_a_document']}/{cited['analyses']} | {cited['documents_cited']} | {pct(cited['document_citation_validity'])} | {pct(cited['citation_fits_claim'])} | {pct(cited['document_citation_accuracy'])} | {pct(cited['section_citation_accuracy'])} | {pct(cited['evidence_citation_validity'])} |"
            )
    columns = sorted({key for row in current["per_scenario"] for key in row["modes"]})
    lines += ["", "## Top-1 by scenario", "", "| Scenario | " + " | ".join(columns) + " |", "|---|" + "---|" * len(columns)]
    for row in current["per_scenario"]:
        cells = [f"{row['modes'][c]['top1']}/{row['modes'][c]['analysed']}" if c in row["modes"] else "-" for c in columns]
        lines.append(f"| {row['scenario']} | " + " | ".join(cells) + " |")

    lines += ["", "## No-fault control runs", "", "| Scenario | Started (IST) | Result | Host CPU mean / max | Peak p95 latency | Crossed the 0.5 s alarm level? |", "|---|---|---|---|---|---|"]
    for row in _optional_json(folder / "host_load_control.json") or []:
        peak = max(row["peak_p95_latency_s"].values(), default=None)
        lines.append(f"| {row['scenario']} | {row['injected_at'][11:19]} | {row['status']} | {row['host_cpu_mean']} / {row['host_cpu_max']} | {peak} s | {'yes' if row['services_over_500ms'] else 'no'} |")
    lines += [
        "",
        "**Limit:** latency never crossed the alarm level in these runs, so the old code would not have alarmed either. They do not prove the false-alarm fix. "
        "The evidence for that fix is the regression tests and re-scoring the saved false alarms.",
    ]

    lines += ["", "## Model benchmark", "", "Model-only prompt on real saved evidence, backend and services stopped. Failed runs are included.", ""]
    lines += ["| Prompt | Model | Requests | Valid JSON | Top-1 | Top-3 | Citations rejected | Mean time | Load time | Generation | Peak RAM |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for label, directory in (("v1", folder / "snapshots" / "benchmark-baseline-prompt-v1"), ("v2", folder / "snapshots" / "benchmark-prompt-v2")):
        for path in sorted(directory.glob("llm_benchmark_*.json")):
            rows = json.loads(path.read_text(encoding="utf-8"))
            good = [r for r in rows if r.get("ok")]
            loads = [r["load_seconds"] for r in rows if r.get("load_seconds")]
            speeds = [r["generate_tokens_per_second"] for r in good if r.get("generate_tokens_per_second")]
            lines.append(
                f"| {label} | {rows[0]['model']} | {len(rows)} | {len(good)}/{len(rows)} | {sum(1 for r in good if r['top1_correct'])}/{len(rows)} | {sum(1 for r in good if r['top3_correct'])}/{len(rows)} "
                f"| {sum(len(r.get('citations_removed') or []) for r in rows)} | {sum(r['total_seconds'] for r in rows) / len(rows):.1f} s "
                f"| {f'{min(loads)}-{max(loads)} s' if loads else 'not recorded'} | {f'{min(speeds)}-{max(speeds)} tokens/s' if speeds else 'not recorded'} | {max(r['peak_ollama_ram_gb'] for r in rows)} GB |"
            )
    lines += ["", "With prompt v1, invalid JSON was caused by an output limit of 350 tokens set too low, which cut answers off. The failed runs are kept in `snapshots/`."]

    value = _optional_json(folder / "model_value_check.json")
    if value:
        lines += ["", "## What the model added in combined mode, prompt v2", "", "| Model | Analyses | Answer usable | Cut off or failed | No valid citation | Explanation added to top cause | Retrieved documents the model cited | Extra model-only ideas |", "|---|---|---|---|---|---|---|---|"]
        for model, row in value.items():
            lines.append(f"| {model} | {row['analyses']} | {row['llm_ok']} | {row['llm_failed']} | {row['llm_no_valid']} | {row['analyses_with_model_explanation_on_top_cause']} | {row['document_citations_by_model']} | {row['extra_llm_only_hypotheses']} |")
        lines += ["", "With prompt v2, retrieval returned 3 documents for every combined analysis and they are recorded with each result, but the model did not cite them. Prompt v3 is scored in the section above."]

    audit = _optional_json(folder / "experiment-audit.json")
    if audit:
        lines += ["", "## Incidents with no fault injected", "", "| Detected (IST) | Incident | Diagnosis when recorded |", "|---|---|---|"]
        for row in audit["incidents_outside_experiments"]:
            lines.append(f"| {row['detected_at'][11:19]} | {row['title']} | {', '.join(row['predicted']) or 'undetermined'} |")

    lines += [
        "",
        "## How to read this",
        "",
        "- These are small samples from one laptop, one incident per scenario, so treat them as counts and not as general accuracy figures.",
        "- The rules and the faults have the same author, and the rules were adjusted after seeing these failures. Rules accuracy shows they recognise these faults, not that they would handle unseen ones.",
        "- Combined mode with rules ranking gets its top answer from the rules whenever the rules have one, so it can't beat rules-only on top-1. What it adds is the model's explanation and document citations.",
        "- The prompt was improved using some of these same scenarios, so LLM results may be slightly optimistic.",
        "- Evidence relevance is the share of the top hypothesis's cited evidence matching patterns written for each fault, which makes it a weak measure.",
        "- Results labelled `v2` in combined mode are from the earlier design, where the model chose the order. They are kept deliberately.",
        "- Results labelled `v3-rules-rank` add the improved retrieval query and citable documents. Retrieval and citation scores use a hand-written mapping from each cause to its guide, and the retrieval changes were adjusted on these same incidents, so they may be optimistic.",
        "",
        "See also `rag_evaluation.md`, `llm_benchmark.md`, `rules_regrade.md`, and `snapshots/` for archived earlier runs, including failed ones.",
    ]
    (folder / "EVALUATION_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(folder / "EVALUATION_REPORT.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["faults", "analyse", "report"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--scenarios")
    parser.add_argument("--modes", default="llm,combined")
    parser.add_argument("--limit", type=int, default=2)
    parser.add_argument("--model")
    parser.add_argument("--batch")
    parser.add_argument("--baseline", help="report: batch to compare against")
    parser.add_argument("--no-wait", action="store_true")
    arguments = parser.parse_args()
    {"faults": run_faults, "analyse": run_analysis, "report": write_report}[arguments.command](client(), arguments)
    sys.exit(0)
