"""Ollama client. The model is loaded per request and unloaded right after (keep_alive=0),
which returns its memory straight away on an 8 GB laptop."""
import json
import time
from dataclasses import dataclass

import httpx

from app.core.config import get_settings


class LLMError(RuntimeError):
    """Carries whatever the model did produce, so a failed run can still be measured and read."""

    def __init__(self, message: str, payload: dict | None = None) -> None:
        super().__init__(message)
        self.payload = payload or {}


@dataclass
class LLMResult:
    data: dict
    raw: str
    total_seconds: float
    prompt_tokens: int | None
    output_tokens: int | None
    load_seconds: float | None = None
    prompt_seconds: float | None = None
    generate_seconds: float | None = None


class OllamaClient:
    def __init__(self, base_url: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self.base_url = base_url or settings.ollama_url
        self.model = model or settings.ollama_model
        self.timeout = settings.llm_timeout_seconds
        self.num_ctx = settings.llm_num_ctx
        self.num_predict = settings.llm_num_predict

    def is_available(self) -> bool:
        try:
            return httpx.get(f"{self.base_url}/api/tags", timeout=3).status_code == 200
        except httpx.HTTPError:
            return False

    def status(self) -> dict:
        # Windows retries a refused connection for about 2 s, which would slow every status check while Ollama is stopped.
        timeout = httpx.Timeout(3, connect=0.5)
        try:
            tags = httpx.get(f"{self.base_url}/api/tags", timeout=timeout).json()
            loaded = httpx.get(f"{self.base_url}/api/ps", timeout=timeout).json()
        except (httpx.HTTPError, ValueError):
            return {"available": False, "configured_model": self.model, "installed": [], "loaded": []}
        return {
            "available": True,
            "configured_model": self.model,
            "installed": [{"name": m["name"], "size": m.get("size")} for m in tags.get("models", [])],
            "loaded": [m["name"] for m in loaded.get("models", [])],
        }

    def generate_json(self, system: str, prompt: str, schema: dict) -> LLMResult:
        body = {
            "model": self.model,
            "system": system,
            "prompt": prompt,
            "format": schema,
            "stream": False,
            "keep_alive": 0,
            "options": {"temperature": 0, "seed": 42, "num_ctx": self.num_ctx, "num_predict": self.num_predict},
        }
        started = time.perf_counter()
        try:
            response = httpx.post(f"{self.base_url}/api/generate", json=body, timeout=self.timeout)
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise LLMError(f"Ollama returned {exc.response.status_code}: {exc.response.text[:200]}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        raw = payload.get("response", "")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            reason = "cut off at the output token limit" if payload.get("done_reason") == "length" else "not valid JSON"
            raise LLMError(f"Model output {reason}: {raw[:200]}", payload) from exc
        def seconds(field: str) -> float | None:
            value = payload.get(field)  # Ollama reports durations in nanoseconds.
            return round(value / 1e9, 2) if value is not None else None

        return LLMResult(
            data, raw, time.perf_counter() - started, payload.get("prompt_eval_count"), payload.get("eval_count"),
            seconds("load_duration"), seconds("prompt_eval_duration"), seconds("eval_duration"),
        )
