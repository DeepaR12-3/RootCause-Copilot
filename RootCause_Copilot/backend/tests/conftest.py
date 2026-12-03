"""Test setup: a real PostgreSQL test database, with fakes only for the outside world."""
import hashlib
import os
import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def _read_env() -> dict:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return {}
    return dict(line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines() if re.match(r"^[A-Z_]+=", line))


_values = _read_env()
_test_url = os.environ.get("TEST_DATABASE_URL") or _values.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
os.environ["DATABASE_URL"] = _test_url or "sqlite:///:memory:"
os.environ.setdefault("JWT_SECRET", "test-secret-" + "x" * 32)
os.environ["DETECTION_ENABLED"] = "false"
os.environ["JOBS_ENABLED"] = "false"
os.environ["ADMIN_PASSWORD"] = ""

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.collectors.base import ClusterEvent, DeploymentInfo, NodeInfo, PodInfo, TraceSummary  # noqa: E402
from app.collectors.metrics import ServiceMetrics  # noqa: E402
from app.core.security import hash_password, login_limiter  # noqa: E402
from app.database.session import SessionLocal, engine  # noqa: E402
from app.models import Base, Incident, User  # noqa: E402
from sqlalchemy import text  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "requires_db: database-backed tests that need PostgreSQL")


def _requires_db(node) -> bool:
    return bool(node.get_closest_marker("requires_db") or "db" in getattr(node, "fixturenames", ()))


@pytest.fixture(scope="session")
def migrated_database(request):
    """Build the schema through the real migrations only for database-backed tests."""
    if not any(_requires_db(item) for item in request.session.items):
        yield
        return
    config = Config(str(ROOT / "backend" / "alembic.ini"))
    os.environ["ALEMBIC_DATABASE_URL"] = _test_url or os.environ["DATABASE_URL"]
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables(request):
    if not _requires_db(request.node):
        yield
        return
    login_limiter.reset()
    names = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {names} CASCADE"))  # TRUNCATE is exempt from the row trigger.
    yield


@pytest.fixture
def db(migrated_database):
    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


class FakeGateway:
    runtime = "local"

    def __init__(self):
        self.pod_list: list[PodInfo] = []
        self.deployment_list: list[DeploymentInfo] = []
        self.event_list: list[ClusterEvent] = []
        self.log_map: dict[tuple[str, bool], str] = {}

    def is_available(self):
        return True

    def nodes(self):
        return [NodeInfo("fake", True)]

    def namespaces(self):
        return ["shop"]

    def pods(self):
        return self.pod_list

    def deployments(self):
        return self.deployment_list

    def events(self):
        return self.event_list

    def logs(self, service, previous=False, tail=200):
        return self.log_map.get((service, previous), "")


class FakeMetrics:
    def __init__(self):
        self.values: dict[str, ServiceMetrics] = {}

    def is_available(self):
        return True

    def snapshot(self):
        return self.values


class FakeTraces:
    def __init__(self):
        self.items: list[TraceSummary] = []

    def is_available(self):
        return True

    def traces(self, service, start, end, limit=50):
        return self.items[:limit]


class FakeControl:
    runtime = "local"

    def __init__(self):
        self.calls = []

    def _record(self, *args):
        self.calls.append(args)
        return {"ok": True}

    def status(self, service):
        return {"healthy": True, "ready": True, "service": service}

    def restart(self, service):
        return self._record("restart", service)

    def scale(self, service, replicas):
        return self._record("scale", service, replicas)

    def kill(self, service):
        return self._record("kill", service)

    def set_env(self, service, env):
        return self._record("set_env", service, env)

    def set_fault(self, service, fault):
        return self._record("set_fault", service, fault)

    def clear_fault(self, service):
        return self._record("clear_fault", service)

    def stop_database(self):
        return self._record("stop_database")

    def start_database(self):
        return self._record("start_database")

    def host_load(self, enabled):
        return self._record("host_load", enabled)


class HashEmbedder:
    """Deterministic bag-of-words embedding: shared words give similar vectors. Needs no model."""

    def embed(self, texts):
        vectors = np.zeros((len(texts), 384), dtype=np.float32)
        for row, text_value in enumerate(texts):
            for word in re.findall(r"[a-z]+", text_value.lower()):
                vectors[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1.0
        norms = np.clip(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9, None)
        return vectors / norms


@pytest.fixture
def gateway():
    return FakeGateway()


@pytest.fixture
def metrics():
    return FakeMetrics()


@pytest.fixture
def traces():
    return FakeTraces()


@pytest.fixture
def control():
    return FakeControl()


@pytest.fixture
def embedder():
    return HashEmbedder()


@pytest.fixture
def vector_store(tmp_path):
    from app.rag.store import VectorStore

    return VectorStore(tmp_path / "index")


def make_user(db, username="alice", role="engineer", password="correct-horse-battery"):
    user = User(username=username, password_hash=hash_password(password), role=role)
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def client(monkeypatch, gateway, metrics, traces, control):
    from app.api import incidents as incidents_api
    from app.api import monitoring as monitoring_api
    from app.api import remediation as remediation_api
    from app.main import app
    from fastapi.testclient import TestClient

    for module, names in (
        (monitoring_api, ("get_gateway", "get_metrics", "get_traces")),
        (incidents_api, ("get_gateway", "get_metrics", "get_traces")),
    ):
        fakes = {"get_gateway": gateway, "get_metrics": metrics, "get_traces": traces}
        for name in names:
            monkeypatch.setattr(module, name, lambda fake=fakes[name]: fake)
    monkeypatch.setattr(remediation_api, "get_control", lambda: control)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(client, db):
    def build(role="engineer", username=None):
        name = username or f"user_{role}"
        make_user(db, name, role)
        response = client.post("/api/v1/auth/login", data={"username": name, "password": "correct-horse-battery"})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return build


@pytest.fixture
def incident(db):
    item = Incident(service_name="payment", type="crash_loop", title="CrashLoopBackOff on payment", severity="critical", affected_services=["payment"], signals=[])
    db.add(item)
    db.commit()
    return item
