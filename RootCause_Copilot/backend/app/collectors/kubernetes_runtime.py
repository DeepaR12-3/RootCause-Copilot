"""Gateway and control for a real Kubernetes cluster, using the official Python client.

Safety: every client is built through _api_client, which refuses any context except the
configured project context (default "rootcause"), so this code cannot reach another cluster.
"""
from app.collectors.base import ClusterEvent, DeploymentInfo, NodeInfo, PodInfo
from app.core.responses import UpstreamUnavailable

ALLOWED_CONTEXT = "rootcause"
READ_TIMEOUT = 5
WRITE_TIMEOUT = 10
# The only services with a fault switch. Clearing a fault may restart one of these and nothing else.
FAULT_SERVICES = frozenset({"storefront", "inventory", "payment"})
FAULT_PATH = "/api/v1/namespaces/{namespace}/services/{name}/proxy/{path}"


class WrongClusterError(RuntimeError):
    pass


class KubernetesApiError(UpstreamUnavailable):
    """Keeps the HTTP status, for the callers that treat one status differently."""

    def __init__(self, status: int | None, reason: str | None) -> None:
        super().__init__("kubernetes", f"{status}: {reason}")
        self.status = status


def check_context(context: str) -> None:
    if context != ALLOWED_CONTEXT:
        raise WrongClusterError(f"Refusing kube context {context!r}; only {ALLOWED_CONTEXT!r} is allowed")


def _api_client(context: str, kubeconfig: str):
    from kubernetes import config
    from kubernetes.config.config_exception import ConfigException

    check_context(context)
    try:
        return config.new_client_from_config(config_file=kubeconfig or None, context=context)
    except ConfigException as exc:
        raise UpstreamUnavailable("kubernetes", f"Could not load the kubeconfig: {exc}") from exc


def _service_of(labels: dict | None, fallback: str) -> str:
    return (labels or {}).get("app", fallback)


def _send(timeout: int, fn, *args, **kwargs):
    """Every call has a time limit, and every API or connection failure is one known exception.
    Anything else is a bug in this code and is left to surface."""
    from kubernetes.client.exceptions import ApiException
    from urllib3.exceptions import HTTPError

    try:
        return fn(*args, _request_timeout=timeout, **kwargs)
    except HTTPError as exc:
        raise UpstreamUnavailable("kubernetes", str(exc)) from exc
    except ApiException as exc:
        raise KubernetesApiError(exc.status, exc.reason) from exc


def _exit_details(terminated) -> dict:
    return {
        "exit_code": terminated.exit_code,
        "reason": terminated.reason,
        "started_at": terminated.started_at.isoformat() if terminated.started_at else None,
        "finished_at": terminated.finished_at.isoformat() if terminated.finished_at else None,
    }


def _event_service(involved) -> str:
    """Pods are named <deployment>-<replicaset hash>-<id> and ReplicaSets <deployment>-<hash>."""
    name = involved.name or ""
    if involved.kind == "Pod":
        return name.rsplit("-", 2)[0]
    return name.rsplit("-", 1)[0] if involved.kind == "ReplicaSet" else name


class KubernetesGateway:
    runtime = "kubernetes"

    def __init__(self, context: str, kubeconfig: str, namespace: str, core=None, apps=None) -> None:
        self.namespace = namespace
        if core is None or apps is None:
            from kubernetes import client

            api = _api_client(context, kubeconfig)
            core, apps = client.CoreV1Api(api), client.AppsV1Api(api)
        self.core, self.apps = core, apps

    def _call(self, fn, *args, **kwargs):
        return _send(READ_TIMEOUT, fn, *args, **kwargs)

    def is_available(self) -> bool:
        try:
            self._call(self.core.list_namespaced_pod, self.namespace, limit=1)
            return True
        except UpstreamUnavailable:
            return False

    def nodes(self) -> list[NodeInfo]:
        result = []
        for node in self._call(self.core.list_node).items:
            status = node.status
            ready = any(c.type == "Ready" and c.status == "True" for c in (status.conditions if status else None) or [])
            version = status.node_info.kubelet_version if status and status.node_info else None
            result.append(NodeInfo(node.metadata.name, ready, version))
        return result

    def namespaces(self) -> list[str]:
        return [item.metadata.name for item in self._call(self.core.list_namespace).items]

    def pods(self) -> list[PodInfo]:
        result = []
        for pod in self._call(self.core.list_namespaced_pod, self.namespace).items:
            status_list = pod.status.container_statuses or []
            first = status_list[0] if status_list else None
            status, reason, last_exit = pod.status.phase, pod.status.reason, None
            restarts = sum(c.restart_count or 0 for c in status_list)
            if first is not None:
                state = first.state
                if state and state.waiting:
                    status = reason = state.waiting.reason
                terminated = first.last_state.terminated if first.last_state else None
                if state and state.terminated:
                    # Exited just now and not yet restarted, so this is newer than last_state.
                    terminated = state.terminated
                    status = reason = terminated.reason or "Terminated"
                if terminated:
                    last_exit = _exit_details(terminated)
            if pod.metadata.deletion_timestamp:
                status = "Terminating"  # Still reports Running, but is on its way out.
            result.append(
                PodInfo(
                    name=pod.metadata.name,
                    service=_service_of(pod.metadata.labels, pod.metadata.name),
                    namespace=pod.metadata.namespace,
                    status=status,
                    ready=bool(status_list) and all(c.ready for c in status_list),
                    restart_count=restarts,
                    last_exit=last_exit,
                    started_at=pod.status.start_time.isoformat() if pod.status.start_time else None,
                    reason=reason,
                    node=pod.spec.node_name,
                )
            )
        return result + self._scaled_to_zero({pod.service for pod in result})

    def _scaled_to_zero(self, running: set[str]) -> list[PodInfo]:
        """A Deployment at 0 replicas has no pods at all, so without this entry a stopped
        service would look the same as one that doesn't exist."""
        return [
            PodInfo(name=item.metadata.name, service=_service_of(item.metadata.labels, item.metadata.name), namespace=item.metadata.namespace, status="ScaledToZero", ready=False)
            for item in self._call(self.apps.list_namespaced_deployment, self.namespace).items
            if item.spec.replicas == 0 and _service_of(item.metadata.labels, item.metadata.name) not in running
        ]

    def deployments(self) -> list[DeploymentInfo]:
        result = []
        for item in self._call(self.apps.list_namespaced_deployment, self.namespace).items:
            conditions = [
                {"type": c.type, "status": c.status, "reason": c.reason, "message": c.message}
                for c in item.status.conditions or []
            ]
            result.append(
                DeploymentInfo(
                    item.metadata.name,
                    item.metadata.namespace,
                    item.spec.replicas or 0,
                    item.status.ready_replicas or 0,
                    conditions,
                )
            )
        return result

    def events(self) -> list[ClusterEvent]:
        result = []
        for event in self._call(self.core.list_namespaced_event, self.namespace).items:
            stamp = event.last_timestamp or event.event_time or event.metadata.creation_timestamp
            result.append(
                ClusterEvent(stamp.isoformat() if stamp else "", _event_service(event.involved_object), event.type, event.reason, event.message or "")
            )
        return sorted(result, key=lambda e: e.time)

    def logs(self, service: str, previous: bool = False, tail: int = 200) -> str:
        """Lines from every pod of the service, because the failing replica may not be the first."""
        pods = self._call(self.core.list_namespaced_pod, self.namespace, label_selector=f"app={service}").items
        return "\n".join(text for text in (self._pod_log(pod.metadata.name, previous, tail) for pod in pods) if text)

    def _pod_log(self, pod: str, previous: bool, tail: int) -> str:
        try:
            # Read raw: the client parses text as JSON first, which rewrites a lone JSON log line as a Python dict.
            response = self._call(self.core.read_namespaced_pod_log, pod, self.namespace, previous=previous, tail_lines=tail, _preload_content=False)
        except KubernetesApiError as exc:
            if exc.status == 400:
                return ""  # No previous container exists yet, or this one hasn't started.
            raise
        return response.data.decode("utf-8", "replace").rstrip("\n")


class KubernetesControl:
    """Write access, built from a separate token. RBAC limits it to the shop namespace."""

    def __init__(self, context: str, kubeconfig: str, namespace: str, core=None, apps=None) -> None:
        self.namespace = namespace
        if core is None or apps is None:
            from kubernetes import client

            api = _api_client(context, kubeconfig)
            core, apps = client.CoreV1Api(api), client.AppsV1Api(api)
        self.core, self.apps = core, apps

    def _write(self, fn, *args, **kwargs):
        return _send(WRITE_TIMEOUT, fn, *args, **kwargs)

    def restart(self, service: str) -> dict:
        from datetime import UTC, datetime

        stamp = datetime.now(UTC).isoformat()
        patch = {"spec": {"template": {"metadata": {"annotations": {"rootcause/restartedAt": stamp}}}}}
        self._write(self.apps.patch_namespaced_deployment, service, self.namespace, patch)
        return {"ok": True}

    def scale(self, service: str, replicas: int) -> dict:
        self._write(self.apps.patch_namespaced_deployment_scale, service, self.namespace, {"spec": {"replicas": replicas}})
        return {"ok": True}

    def kill(self, service: str) -> dict:
        pods = self._write(self.core.list_namespaced_pod, self.namespace, label_selector=f"app={service}").items
        for pod in pods:
            self._write(self.core.delete_namespaced_pod, pod.metadata.name, self.namespace)
        return {"ok": True, "deleted": len(pods)}

    def set_env(self, service: str, env: dict[str, str]) -> dict:
        """Merge env vars into the service's container; a value of "" removes the override's effect."""
        deployment = self._write(self.apps.read_namespaced_deployment, service, self.namespace)
        container = deployment.spec.template.spec.containers[0]
        patch = {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {"name": container.name, "env": [{"name": k, "value": v} for k, v in env.items()]}
                        ]
                    }
                }
            }
        }
        self._write(self.apps.patch_namespaced_deployment, service, self.namespace, patch)
        return {"ok": True}

    def _proxy(self, method: str, service: str, body: dict | None) -> dict:
        """The API-server proxy forwards this to the service's fault switch. The client's generated
        proxy methods can't send a request body, so this builds the same request directly."""
        if service not in FAULT_SERVICES:
            raise UpstreamUnavailable("kubernetes", f"{service!r} has no fault switch")
        self._write(
            self.core.api_client.call_api, FAULT_PATH, method,
            path_params={"namespace": self.namespace, "name": f"{service}:8080", "path": "__fault"},
            body=body, header_params={"Content-Type": "application/json", "Accept": "application/json"},
            auth_settings=["BearerToken"], response_type="object",
        )
        return {"ok": True}

    def set_fault(self, service: str, fault: dict) -> dict:
        return self._proxy("POST", service, fault)

    def clear_fault(self, service: str) -> dict:
        """A Service only forwards to ready pods, so a readiness fault blocks its own removal (503).
        Faults live in process memory, so restarting the sample service clears them too."""
        try:
            return self._proxy("DELETE", service, None)
        except KubernetesApiError as exc:
            if exc.status != 503:
                raise
        self.restart(service)
        return {"ok": True, "cleared_by": "restart"}

    def stop_database(self) -> dict:
        return self.scale("shop-db", 0)

    def start_database(self) -> dict:
        return self.scale("shop-db", 1)

    def host_load(self, enabled: bool) -> dict:
        raise UpstreamUnavailable("kubernetes", "The host-load control runs only on the local runtime")
