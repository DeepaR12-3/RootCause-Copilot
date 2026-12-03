"""Gateway and control for the local runtime, talking to sample-services/supervisor.py."""
import httpx

from app.collectors.base import ClusterEvent, DeploymentInfo, NodeInfo, PodInfo
from app.core.responses import UpstreamUnavailable

SERVICE_PORTS = {"storefront": 8101, "inventory": 8102, "payment": 8103}
NAMESPACE = "shop"


class LocalGateway:
    runtime = "local"

    def __init__(self, supervisor_url: str) -> None:
        self.client = httpx.Client(base_url=supervisor_url, timeout=5)

    def _state(self) -> dict:
        try:
            response = self.client.get("/state")
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable("supervisor", str(exc)) from exc

    def is_available(self) -> bool:
        try:
            self._state()
            return True
        except UpstreamUnavailable:
            return False

    def nodes(self) -> list[NodeInfo]:
        self._state()
        return [NodeInfo("localhost", True, None, "Local process runtime (not Kubernetes)")]

    def namespaces(self) -> list[str]:
        return [NAMESPACE]

    def pods(self) -> list[PodInfo]:
        return [
            PodInfo(
                name=p["name"],
                service=p["service"],
                namespace=NAMESPACE,
                status=p["status"],
                ready=p["ready"],
                restart_count=p["restart_count"],
                last_exit=p["last_exit"],
                started_at=p["started_at"],
                reason=p["reason"],
                node="localhost",
                memory_bytes=p["memory_bytes"],
                memory_limit_mb=p["memory_limit_mb"],
            )
            for p in self._state()["pods"]
        ]

    def deployments(self) -> list[DeploymentInfo]:
        return [
            DeploymentInfo(p["name"], NAMESPACE, p["replicas"], p["ready_replicas"])
            for p in self._state()["pods"]
        ]

    def events(self) -> list[ClusterEvent]:
        return [
            ClusterEvent(e["time"], e["service"], e["type"], e["reason"], e["message"])
            for e in self._state()["events"]
        ]

    def logs(self, service: str, previous: bool = False, tail: int = 200) -> str:
        try:
            response = self.client.get(f"/logs/{service}", params={"previous": int(previous), "tail": tail})
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable("supervisor", str(exc)) from exc
        return response.text if response.status_code == 200 else ""


class LocalControl:
    def __init__(self, supervisor_url: str) -> None:
        self.client = httpx.Client(base_url=supervisor_url, timeout=60)

    def _post(self, path: str, body: dict | None = None) -> dict:
        try:
            response = self.client.post(path, json=body or {})
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable("supervisor", str(exc)) from exc

    def restart(self, service: str) -> dict:
        if service == "shop-db":
            return self.start_database()
        return self._post(f"/actions/restart/{service}")

    def scale(self, service: str, replicas: int) -> dict:
        return self._post(f"/actions/scale/{service}", {"replicas": replicas})

    def kill(self, service: str) -> dict:
        return self._post(f"/actions/kill/{service}")

    def set_env(self, service: str, env: dict[str, str]) -> dict:
        return self._post(f"/actions/env/{service}", {"env": env})

    def _service_fault(self, method: str, service: str, body: dict | None = None) -> dict:
        url = f"http://127.0.0.1:{SERVICE_PORTS[service]}/__fault"
        try:
            response = httpx.request(method, url, json=body, timeout=5)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise UpstreamUnavailable(service, str(exc)) from exc

    def set_fault(self, service: str, fault: dict) -> dict:
        return self._service_fault("POST", service, fault)

    def clear_fault(self, service: str) -> dict:
        return self._service_fault("DELETE", service)

    def stop_database(self) -> dict:
        return self._post("/actions/database/stop")

    def start_database(self) -> dict:
        return self._post("/actions/database/start")

    def host_load(self, enabled: bool) -> dict:
        return self._post(f"/actions/host-load/{'start' if enabled else 'stop'}")
