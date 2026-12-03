"""Trace sources: a local span file, or Jaeger's query API. Both return TraceSummary."""
import json
import os
from collections import defaultdict
from pathlib import Path

import httpx

from app.collectors.base import TraceSummary
from app.core.responses import UpstreamUnavailable

TAIL_BYTES = 3 * 1024 * 1024


def summarise(trace_id: str, spans: list[dict]) -> TraceSummary:
    spans = sorted(spans, key=lambda s: s["start"])
    ids = {s["span_id"] for s in spans}
    root = next((s for s in spans if s.get("parent_id") not in ids), spans[0])
    start = min(s["start"] for s in spans)
    end = max(s["end"] for s in spans)
    return TraceSummary(
        trace_id=trace_id,
        root=root["name"],
        service=root.get("service") or "unknown",
        start=start,
        duration_ms=round((end - start) * 1000, 1),
        error=any(s.get("error") for s in spans),
        spans=spans,
    )


class FileTraceSource:
    def __init__(self, path: Path) -> None:
        self.path = path

    def is_available(self) -> bool:
        return self.path.exists()

    def _recent_spans(self) -> list[dict]:
        if not self.path.exists():
            return []
        with open(self.path, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - TAIL_BYTES))
            lines = handle.read().decode("utf-8", errors="replace").splitlines()
        spans = []
        for line in lines[1:] if size > TAIL_BYTES else lines:
            try:
                spans.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # A line can be half-written while a service flushes.
        return spans

    def traces(self, service: str | None, start: float, end: float, limit: int = 50) -> list[TraceSummary]:
        grouped: dict[str, list[dict]] = defaultdict(list)
        for span in self._recent_spans():
            if start <= span["start"] <= end:
                grouped[span["trace_id"]].append(span)
        result = [
            summarise(trace_id, spans)
            for trace_id, spans in grouped.items()
            if service is None or any(s.get("service") == service for s in spans)
        ]
        result.sort(key=lambda t: t.start, reverse=True)
        return result[:limit]


class JaegerTraceSource:
    def __init__(self, base_url: str) -> None:
        self.client = httpx.Client(base_url=base_url, timeout=5)

    def is_available(self) -> bool:
        try:
            return self.client.get("/api/services").status_code == 200
        except httpx.HTTPError:
            return False

    def traces(self, service: str | None, start: float, end: float, limit: int = 50) -> list[TraceSummary]:
        params = {"service": service or "storefront", "start": int(start * 1e6), "end": int(end * 1e6), "limit": limit}
        try:
            response = self.client.get("/api/traces", params=params)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable("jaeger", str(exc)) from exc
        result = []
        for trace in response.json().get("data", []):
            processes = trace.get("processes", {})
            spans = []
            for span in trace.get("spans", []):
                tags = {t["key"]: t["value"] for t in span.get("tags", [])}
                parents = [r["spanID"] for r in span.get("references", []) if r.get("refType") == "CHILD_OF"]
                spans.append(
                    {
                        "trace_id": trace["traceID"],
                        "span_id": span["spanID"],
                        "parent_id": parents[0] if parents else None,
                        "name": span["operationName"],
                        "service": processes.get(span.get("processID"), {}).get("serviceName"),
                        "start": span["startTime"] / 1e6,
                        "end": (span["startTime"] + span["duration"]) / 1e6,
                        "error": bool(tags.get("error")),
                        "status_message": tags.get("otel.status_description"),
                        "attributes": {k: str(v) for k, v in tags.items()},
                    }
                )
            if spans:
                result.append(summarise(trace["traceID"], spans))
        return result
