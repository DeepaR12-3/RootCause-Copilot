"""Shared plumbing for the sample services: metrics, traces, JSON logs, probes, faults.

The same code runs locally and in Kubernetes. Failure switches exist only when
FAULTS_ENABLED=true, so a normal deployment has no way to trigger them.
"""
import asyncio
import json
import logging
import os
import random
import sys
import threading
import time
from datetime import UTC, datetime

import httpx
import psutil
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Status, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

REQUESTS = Counter("http_requests_total", "HTTP requests", ["service", "route", "status"])
LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["service"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
DB_ERRORS = Counter("db_errors_total", "Failed database operations", ["service"])
UPSTREAM_ERRORS = Counter("upstream_errors_total", "Failed upstream calls", ["service", "upstream", "kind"])
UPSTREAM_LATENCY = Histogram(
    "upstream_request_duration_seconds",
    "Upstream call latency",
    ["service", "upstream"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
CPU_PERCENT = Gauge("service_cpu_percent", "CPU use, as percent of one core", ["service"])
MEMORY_BYTES = Gauge("service_memory_bytes", "Resident memory", ["service"])
MEMORY_LIMIT = Gauge("service_memory_limit_bytes", "Configured memory limit", ["service"])
READY = Gauge("service_ready", "1 when the service reports ready", ["service"])
# What the whole machine is doing, so a slow laptop isn't mistaken for a slow network.
HOST_CPU = Gauge("host_cpu_percent", "CPU use of the whole host or node", ["service"])
HOST_MEMORY = Gauge("host_memory_available_bytes", "Memory still available on the host or node", ["service"])

_propagator = TraceContextTextMapPropagator()


class JsonLogFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        ctx = trace.get_current_span().get_span_context()
        entry = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "message": record.getMessage(),
        }
        if ctx.is_valid:
            entry["trace_id"] = format(ctx.trace_id, "032x")
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)


class JsonFileSpanExporter(SpanExporter):
    """Writes finished spans as JSON lines, for local runs without Jaeger."""

    def __init__(self, path: str) -> None:
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def export(self, spans: list[ReadableSpan]) -> SpanExportResult:
        lines = []
        for span in spans:
            ctx = span.get_span_context()
            lines.append(
                json.dumps(
                    {
                        "trace_id": format(ctx.trace_id, "032x"),
                        "span_id": format(ctx.span_id, "016x"),
                        "parent_id": format(span.parent.span_id, "016x") if span.parent else None,
                        "name": span.name,
                        "service": span.resource.attributes.get("service.name"),
                        "start": span.start_time / 1e9,
                        "end": span.end_time / 1e9,
                        "error": span.status.status_code == StatusCode.ERROR,
                        "status_message": span.status.description,
                        "attributes": {k: str(v) for k, v in (span.attributes or {}).items()},
                    }
                )
            )
        try:
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
        except OSError:
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS


class FaultState:
    """Switches flipped by the fault lab; all off by default."""

    def __init__(self) -> None:
        self.http_500_ratio = 0.0
        self.upstream_latency_ms = 0
        self.upstream_loss_ratio = 0.0
        self.ready_fail = False
        self.cpu_burn = False
        self.memory_growth_mb = 0
        self.allocations: list[bytearray] = []

    def clear(self) -> None:
        self.__init__()


def _setup_tracing(name: str) -> trace.Tracer:
    provider = TracerProvider(resource=Resource.create({"service.name": name}))
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    trace_file = os.environ.get("TRACE_FILE")
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(f"{endpoint}/v1/traces")))
    elif trace_file:
        provider.add_span_processor(BatchSpanProcessor(JsonFileSpanExporter(trace_file), schedule_delay_millis=2000))
    return provider.get_tracer(name)


def _background_loops(name: str, faults: FaultState, stop: threading.Event) -> None:
    process = psutil.Process()
    process.cpu_percent()
    psutil.cpu_percent()
    limit_mb = int(os.environ.get("MEMORY_LIMIT_MB", "0"))
    if limit_mb:
        MEMORY_LIMIT.labels(name).set(limit_mb * 1024 * 1024)
    while not stop.wait(2):
        CPU_PERCENT.labels(name).set(process.cpu_percent())
        MEMORY_BYTES.labels(name).set(process.memory_info().rss)
        READY.labels(name).set(0 if faults.ready_fail else 1)
        HOST_CPU.labels(name).set(psutil.cpu_percent())
        HOST_MEMORY.labels(name).set(psutil.virtual_memory().available)
        if faults.memory_growth_mb:
            block = bytearray(faults.memory_growth_mb * 1024 * 1024)
            block[::4096] = b"\x01" * len(block[::4096])  # touch pages so they are really resident
            faults.allocations.append(block)


def _cpu_burner(faults: FaultState, stop: threading.Event) -> None:
    while not stop.is_set():
        if faults.cpu_burn:
            sum(i * i for i in range(20000))
        else:
            stop.wait(0.5)


def create_service(name: str) -> tuple[FastAPI, FaultState, trace.Tracer, logging.Logger]:
    logger = logging.getLogger(name)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter(name))
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False

    tracer = _setup_tracing(name)
    faults = FaultState()
    app = FastAPI(title=name, docs_url=None, redoc_url=None, openapi_url=None)
    stop = threading.Event()

    @app.on_event("startup")
    def start_loops() -> None:
        threading.Thread(target=_background_loops, args=(name, faults, stop), daemon=True).start()
        threading.Thread(target=_cpu_burner, args=(faults, stop), daemon=True).start()
        logger.info("service started")

    @app.on_event("shutdown")
    def stop_loops() -> None:
        stop.set()

    @app.middleware("http")
    async def observe(request: Request, call_next):
        path = request.url.path
        if path in ("/health", "/ready", "/metrics") or path.startswith("/__fault"):
            return await call_next(request)
        token = otel_context.attach(_propagator.extract(dict(request.headers)))
        started = time.perf_counter()
        status = 500
        try:
            with tracer.start_as_current_span(f"{request.method} {path}") as span:
                try:
                    if faults.http_500_ratio and random.random() < faults.http_500_ratio:
                        logger.error("unhandled exception while processing request: KeyError 'currency'")
                        response = JSONResponse({"detail": "internal error"}, status_code=500)
                    else:
                        response = await call_next(request)
                    status = response.status_code
                    span.set_attribute("http.status_code", status)
                    if status >= 500:
                        span.set_status(Status(StatusCode.ERROR, f"HTTP {status}"))
                    return response
                except Exception as exc:
                    logger.exception("unhandled exception while processing request")
                    span.record_exception(exc)
                    span.set_status(Status(StatusCode.ERROR, str(exc)))
                    return JSONResponse({"detail": "internal error"}, status_code=500)
        finally:
            REQUESTS.labels(name, path, str(status)).inc()
            LATENCY.labels(name).observe(time.perf_counter() - started)
            otel_context.detach(token)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    async def ready() -> Response:
        if faults.ready_fail:
            logger.warning("readiness check failing: dependency warm-up not complete")
            return JSONResponse({"status": "not ready"}, status_code=503)
        return JSONResponse({"status": "ready"})

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    if os.environ.get("FAULTS_ENABLED") == "true":

        @app.post("/__fault")
        async def set_fault(body: dict) -> dict:
            faults.http_500_ratio = float(body.get("http_500_ratio", faults.http_500_ratio))
            faults.upstream_latency_ms = int(body.get("upstream_latency_ms", faults.upstream_latency_ms))
            faults.upstream_loss_ratio = float(body.get("upstream_loss_ratio", faults.upstream_loss_ratio))
            faults.ready_fail = bool(body.get("ready_fail", faults.ready_fail))
            faults.cpu_burn = bool(body.get("cpu_burn", faults.cpu_burn))
            faults.memory_growth_mb = int(body.get("memory_growth_mb", faults.memory_growth_mb))
            return {"ok": True}

        @app.delete("/__fault")
        async def clear_fault() -> dict:
            faults.clear()
            return {"ok": True}

    return app, faults, tracer, logger


class UpstreamClient:
    """HTTP client that records metrics, propagates traces and logs failures."""

    def __init__(self, service: str, upstream: str, base_url: str, faults: FaultState, logger: logging.Logger) -> None:
        self.service, self.upstream, self.faults, self.logger = service, upstream, faults, logger
        self.client = httpx.AsyncClient(base_url=base_url, timeout=1.5)

    async def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        headers: dict[str, str] = {}
        _propagator.inject(headers)
        started = time.perf_counter()
        try:
            if self.faults.upstream_latency_ms:
                await asyncio.sleep(self.faults.upstream_latency_ms / 1000)
            if self.faults.upstream_loss_ratio and random.random() < self.faults.upstream_loss_ratio:
                await asyncio.sleep(1.5)
                raise httpx.ReadTimeout("no response before timeout")
            response = await self.client.request(method, path, headers=headers, **kwargs)
        except httpx.TimeoutException as exc:
            UPSTREAM_ERRORS.labels(self.service, self.upstream, "timeout").inc()
            self.logger.error("request to %s timed out: %s", self.upstream, exc)
            raise
        except httpx.TransportError as exc:
            UPSTREAM_ERRORS.labels(self.service, self.upstream, "connection").inc()
            self.logger.error("connection to %s failed: %s", self.upstream, exc)
            raise
        finally:
            UPSTREAM_LATENCY.labels(self.service, self.upstream).observe(time.perf_counter() - started)
        if response.status_code >= 500:
            UPSTREAM_ERRORS.labels(self.service, self.upstream, "http_5xx").inc()
            self.logger.error("%s returned HTTP %s for %s", self.upstream, response.status_code, path)
        return response


def require_int_env(name: str, default: str) -> int:
    """Read an integer setting; bad configuration stops the service at startup."""
    value = os.environ.get(name, default)
    try:
        return int(value)
    except ValueError:
        print(
            json.dumps(
                {
                    "ts": datetime.now(UTC).isoformat(),
                    "level": "CRITICAL",
                    "message": f"invalid configuration: {name}={value!r} is not an integer",
                }
            ),
            flush=True,
        )
        raise SystemExit(78) from None
