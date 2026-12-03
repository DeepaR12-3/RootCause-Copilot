"""Builds the collectors for the configured runtime. Tests replace these with fakes."""
from functools import lru_cache

from app.core.config import get_settings
from app.core.responses import UpstreamUnavailable


@lru_cache
def get_gateway():
    settings = get_settings()
    if settings.runtime == "kubernetes":
        from app.collectors.kubernetes_runtime import KubernetesGateway

        # Without this, the client would fall back to the user's own kubeconfig and its admin rights.
        if not settings.kubeconfig_path:
            raise UpstreamUnavailable("kubernetes", "KUBECONFIG_PATH must name the read-only investigator's kubeconfig")
        return KubernetesGateway(settings.kube_context, settings.kubeconfig_path, settings.kube_namespace)
    from app.collectors.local_runtime import LocalGateway

    return LocalGateway(settings.supervisor_url)


def _control(kubeconfig: str):
    settings = get_settings()
    if settings.runtime == "kubernetes":
        from app.collectors.kubernetes_runtime import KubernetesControl

        if not kubeconfig:
            raise RuntimeError("A separate restricted kubeconfig is required for write access")
        return KubernetesControl(settings.kube_context, kubeconfig, settings.kube_namespace)
    from app.collectors.local_runtime import LocalControl

    return LocalControl(settings.supervisor_url)


@lru_cache
def get_control():
    """Approved remediation only, using the rootcause-remediator identity."""
    return _control(get_settings().remediator_kubeconfig_path)


@lru_cache
def get_lab_control():
    """Fault lab only, using the rootcause-faultlab identity."""
    return _control(get_settings().faultlab_kubeconfig_path)


@lru_cache
def get_metrics():
    from app.collectors.metrics import PrometheusClient

    return PrometheusClient(get_settings().prometheus_url)


@lru_cache
def get_traces():
    settings = get_settings()
    if settings.runtime == "kubernetes":
        from app.collectors.traces import JaegerTraceSource

        return JaegerTraceSource(settings.jaeger_url)
    from app.collectors.traces import FileTraceSource

    return FileTraceSource(settings.resolve_path(settings.trace_file))
