"""Fixed list of root-cause categories. Every diagnosis mode must answer from this list,
which is what makes predictions comparable with the known injected fault."""

CAUSES: dict[str, str] = {
    "pod_terminated": "Container was terminated externally",
    "app_crash": "Application crashes at startup or runtime",
    "memory_exhaustion": "Memory limit exceeded (OOM)",
    "cpu_saturation": "CPU saturation",
    "host_resource_pressure": "The whole host is short of CPU or memory",
    "db_unavailable": "Database unavailable",
    "network_latency": "Network latency between services",
    "packet_loss": "Network packet loss between services",
    "invalid_config": "Invalid application configuration",
    "application_error": "Application-level errors (HTTP 500)",
    "readiness_failure": "Readiness probe failure",
    "dependency_failure": "Upstream service failure",
    "image_pull_failure": "Container image cannot be pulled",
    "scheduling_failure": "Pod cannot be scheduled",
    "rollout_failure": "Deployment rollout failure",
}
