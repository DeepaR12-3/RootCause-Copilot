"""Application settings, read from environment variables and the project .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    runtime: str = Field(default="local", pattern="^(local|kubernetes)$")
    kube_context: str = "rootcause"
    kubeconfig_path: str = ""  # Read-only investigator identity.
    remediator_kubeconfig_path: str = ""
    faultlab_kubeconfig_path: str = ""
    kube_namespace: str = "shop"

    database_url: str
    test_database_url: str = ""

    jwt_secret: str = Field(min_length=32)
    jwt_expire_minutes: int = 120
    admin_username: str = "admin"
    admin_password: str = ""

    prometheus_url: str = "http://127.0.0.1:9090"
    jaeger_url: str = "http://127.0.0.1:16686"
    supervisor_url: str = "http://127.0.0.1:7000"
    trace_file: str = ".local/traces/spans.jsonl"

    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2:1b"
    llm_timeout_seconds: int = 600
    llm_num_ctx: int = 2048
    llm_num_predict: int = 600  # 350 and then 450 each cut some answers off mid-JSON in real runs.

    embedding_model_dir: str = ".local/huggingface/all-MiniLM-L6-v2"
    vector_index_dir: str = "data/vector_index"

    detection_enabled: bool = True
    detection_interval_seconds: int = 15
    jobs_enabled: bool = True

    # Thresholds are defaults; the Settings page overrides them in the database.
    threshold_cpu_percent: float = 70.0
    threshold_memory_percent: float = 85.0
    threshold_error_ratio: float = 0.2
    threshold_latency_seconds: float = 0.5
    threshold_restart_delta: int = 1
    resolve_after_clean_polls: int = 4

    def resolve_path(self, value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else PROJECT_ROOT / path


@lru_cache
def get_settings() -> Settings:
    return Settings()
