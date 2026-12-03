"""Common view of a runtime, so detection and diagnosis don't care where services run."""
from dataclasses import asdict, dataclass, field
from typing import Protocol

# Which service calls which. Used to scope evidence and to find the deepest failing component.
TOPOLOGY: dict[str, list[str]] = {
    "storefront": ["inventory", "payment"],
    "inventory": ["shop-db"],
    "payment": ["shop-db"],
    "shop-db": [],
}


def dependencies_of(service: str) -> set[str]:
    found: set[str] = set()
    stack = list(TOPOLOGY.get(service, []))
    while stack:
        item = stack.pop()
        if item not in found:
            found.add(item)
            stack.extend(TOPOLOGY.get(item, []))
    return found


def dependents_of(service: str) -> set[str]:
    return {name for name in TOPOLOGY if service in dependencies_of(name)}


def depth(service: str) -> int:
    """0 for the entry point; larger means further down the call chain."""
    return max((depth(parent) + 1 for parent, deps in TOPOLOGY.items() if service in deps), default=0)


def related(a: str, b: str) -> bool:
    return a == b or a in dependencies_of(b) or b in dependencies_of(a) or bool(dependencies_of(a) & dependencies_of(b))


@dataclass
class PodInfo:
    name: str
    service: str
    namespace: str
    status: str
    ready: bool
    restart_count: int = 0
    last_exit: dict | None = None
    started_at: str | None = None
    reason: str | None = None
    node: str | None = None
    memory_bytes: int | None = None
    memory_limit_mb: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DeploymentInfo:
    name: str
    namespace: str
    replicas: int
    ready_replicas: int
    conditions: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class NodeInfo:
    name: str
    ready: bool
    kubelet_version: str | None = None
    detail: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ClusterEvent:
    time: str
    service: str
    type: str
    reason: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TraceSummary:
    trace_id: str
    root: str
    service: str
    start: float
    duration_ms: float
    error: bool
    spans: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


class ClusterGateway(Protocol):
    """Read-only view. Nothing here can change the runtime."""

    runtime: str

    def is_available(self) -> bool: ...
    def nodes(self) -> list[NodeInfo]: ...
    def namespaces(self) -> list[str]: ...
    def pods(self) -> list[PodInfo]: ...
    def deployments(self) -> list[DeploymentInfo]: ...
    def events(self) -> list[ClusterEvent]: ...
    def logs(self, service: str, previous: bool = False, tail: int = 200) -> str: ...


class RuntimeControl(Protocol):
    """Write operations. Used only by the fault lab and the approved remediation executor."""

    def restart(self, service: str) -> dict: ...
    def scale(self, service: str, replicas: int) -> dict: ...
    def kill(self, service: str) -> dict: ...
    def set_env(self, service: str, env: dict[str, str]) -> dict: ...
    def set_fault(self, service: str, fault: dict) -> dict: ...
    def clear_fault(self, service: str) -> dict: ...
    def stop_database(self) -> dict: ...
    def start_database(self) -> dict: ...
    def host_load(self, enabled: bool) -> dict: ...
