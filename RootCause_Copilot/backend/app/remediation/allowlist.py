"""The only actions the platform can ever run. There is no free-form command path:
an action is a type from this table plus validated parameters, and the LLM has no way to
add to it. Recommendations come from this code, not from model output."""
from dataclasses import dataclass

from app.core.config import get_settings

ALLOWED_TARGETS = {"storefront", "inventory", "payment", "shop-db"}
MAX_REPLICAS = 3


def _replica_limits() -> tuple[int, int]:
    return (1, 1) if get_settings().runtime == "local" else (1, MAX_REPLICAS)


@dataclass(frozen=True)
class ActionSpec:
    risk: str
    disruptive: bool
    executable: bool
    description: str


ACTIONS: dict[str, ActionSpec] = {
    "restart_deployment": ActionSpec("medium", True, True, "Restart the service, which briefly interrupts it"),
    "scale_deployment": ActionSpec("medium", True, True, "Change the service's replica count"),
    "inspect_db_connectivity": ActionSpec("low", False, True, "Read-only check of whether the database accepts connections"),
    "correct_configuration": ActionSpec("high", True, False, "A person must correct the configuration value and redeploy"),
    "review_resource_limits": ActionSpec("low", False, False, "A person should review the memory and CPU limits"),
    "review_network_path": ActionSpec("low", False, False, "A person should check the network path between services"),
    "review_application_logs": ActionSpec("low", False, False, "A person should fix the defect shown in the logs"),
}

# Which actions make sense for each root cause.
RECOMMENDATIONS: dict[str, list[tuple[str, str]]] = {
    "pod_terminated": [("review_application_logs", "Find out what stopped the container; it has already restarted.")],
    "app_crash": [
        ("review_application_logs", "The crash reason is in the previous container's logs."),
        ("restart_deployment", "Worth trying only after the crash cause is understood."),
    ],
    "memory_exhaustion": [
        ("review_resource_limits", "Compare real memory use with the limit, and check for a leak."),
        ("restart_deployment", "Clears the current memory use, but won't fix a leak."),
    ],
    "cpu_saturation": [
        ("scale_deployment", "More replicas share the load, if the work can be split."),
        ("review_resource_limits", "Check whether the CPU limit matches the workload."),
    ],
    "host_resource_pressure": [("review_resource_limits", "Find what else is using the machine; the services themselves may be fine.")],
    "db_unavailable": [
        ("inspect_db_connectivity", "Confirm whether the database is accepting connections."),
        ("restart_deployment", "Restart the database if it is confirmed down."),
    ],
    "network_latency": [("review_network_path", "Check for congestion or a recent network policy change.")],
    "packet_loss": [("review_network_path", "Check for packet loss on the path between the services.")],
    "invalid_config": [("correct_configuration", "Fix the value named in the startup log, then redeploy.")],
    "application_error": [
        ("review_application_logs", "The failing code path is in the error logs."),
        ("restart_deployment", "May clear bad in-memory state; won't fix a code defect."),
    ],
    "readiness_failure": [
        ("review_application_logs", "Find out why the readiness check reports failure."),
        ("restart_deployment", "May help if the service is stuck while starting up."),
    ],
    "dependency_failure": [("restart_deployment", "Restart the failing upstream, not the service reporting errors.")],
    "image_pull_failure": [("correct_configuration", "Fix the image name or registry credentials.")],
    "scheduling_failure": [("review_resource_limits", "Lower the requests or free capacity on the node.")],
    "rollout_failure": [("review_application_logs", "Find out why the new version isn't becoming ready.")],
}


class ActionNotAllowed(ValueError):
    pass


def validate_action(action_type: str, target: str, parameters: dict | None) -> dict:
    """Raises unless this exact action is allowed. Returns only the recognised parameters."""
    if action_type not in ACTIONS:
        raise ActionNotAllowed(f"Unknown action: {action_type}")
    if target not in ALLOWED_TARGETS:
        raise ActionNotAllowed(f"Target not allowed: {target}")
    parameters = parameters or {}
    if action_type == "scale_deployment":
        min_replicas, max_replicas = _replica_limits()
        replicas = parameters.get("replicas", min_replicas)
        if not isinstance(replicas, int) or isinstance(replicas, bool) or not min_replicas <= replicas <= max_replicas:
            runtime = get_settings().runtime
            raise ActionNotAllowed(f"replicas must be an integer from {min_replicas} to {max_replicas} for the {runtime} runtime")
        if target == "shop-db":
            raise ActionNotAllowed("The database cannot be scaled")
        return {"replicas": replicas}
    return {}
