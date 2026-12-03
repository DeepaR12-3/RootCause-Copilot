"""Request bodies. Responses are plain dictionaries wrapped in the common envelope."""
from typing import Literal

from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=12, max_length=128)
    role: Literal["viewer", "engineer", "admin"] = "viewer"


class IncidentCreate(BaseModel):
    service_name: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=3, max_length=255)
    severity: Literal["info", "warning", "critical"] = "warning"


class DiagnoseRequest(BaseModel):
    mode: Literal["rules", "llm", "combined"] = "combined"


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    k: int = Field(default=5, ge=1, le=20)


class ThresholdsUpdate(BaseModel):
    cpu_percent: float | None = Field(default=None, gt=0, le=400)
    memory_percent: float | None = Field(default=None, gt=0, le=100)
    error_ratio: float | None = Field(default=None, gt=0, le=1)
    latency_seconds: float | None = Field(default=None, gt=0, le=60)
    restart_delta: int | None = Field(default=None, ge=1, le=100)
    host_cpu_percent: float | None = Field(default=None, gt=0, le=100)
    host_memory_min_mb: float | None = Field(default=None, ge=0, le=64000)


class BatchRequest(BaseModel):
    scenarios: list[str] = Field(min_length=1, max_length=20)
    repeats: int = Field(default=1, ge=1, le=10)


class ReanalyseRequest(BaseModel):
    modes: list[Literal["rules", "llm", "combined"]] = Field(min_length=1)
    model: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._:-]{1,64}$")
    batch_id: str | None = None
    scenarios: list[str] | None = None
    limit_per_scenario: int = Field(default=10, ge=1, le=20)
