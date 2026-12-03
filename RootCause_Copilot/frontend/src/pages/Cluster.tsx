import { Card, Empty, ErrorBanner, Loading, Notice, PageHeader, PodStatus, StatTile, Status, Table, Unavailable, formatPercent, formatTime } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";
import type { ClusterEvent, ClusterOverview } from "../types";

function megabytes(bytes: number | null | undefined): string {
  return bytes == null ? "—" : `${(bytes / 1048576).toFixed(0)} MB`;
}

export function Cluster() {
  const { data, error } = usePoll(() => api.get<ClusterOverview>("/cluster/overview"), 5000);
  const events = usePoll(() => api.get<ClusterEvent[]>("/cluster/events?limit=30"), 5000);

  return (
    <>
      <PageHeader title="Cluster health" subtitle="Nodes, workloads and recent events" />
      <ErrorBanner message={error} />
      {data?.runtime === "local" && (
        <Notice>Running on the <strong>local runtime</strong>: real processes managed by a small supervisor that imitates Kubernetes behaviour. This is not a Kubernetes cluster.</Notice>
      )}
      {!data ? (error ? <Card><Unavailable /></Card> : <Loading />) : (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Nodes ready" value={`${data.nodes.filter((n) => n.ready).length} / ${data.nodes.length}`} />
            <StatTile label="Namespaces" value={data.namespaces.length} hint={data.namespaces.join(", ")} />
            <StatTile label="Pods healthy" value={`${data.healthy_pods} / ${data.total_pods}`} />
            <StatTile label="Restarts" value={data.pods.reduce((sum, pod) => sum + pod.restart_count, 0)} hint="Total across all pods" />
          </div>

          <Card title="Pods" className="mb-4">
            <Table headers={["Pod", "Namespace", "State", "Restarts", "CPU", "Memory", "Last exit", "Started"]}>
              {data.pods.map((pod) => {
                const metric = data.metrics[pod.service];
                const used = metric?.memory_bytes ?? pod.memory_bytes;
                const limit = metric?.memory_limit_bytes ?? (pod.memory_limit_mb ? pod.memory_limit_mb * 1048576 : null);
                return (
                  <tr key={pod.name}>
                    <td className="font-medium">{pod.name}</td>
                    <td className="text-ink2">{pod.namespace}</td>
                    <td><PodStatus status={pod.status} ready={pod.ready} /></td>
                    <td className="tabular">{pod.restart_count}</td>
                    <td className="tabular">{metric?.cpu_percent != null ? `${metric.cpu_percent.toFixed(0)}%` : "—"}</td>
                    <td className="tabular whitespace-nowrap">{megabytes(used)}{used && limit ? ` (${formatPercent(used / limit)})` : ""}</td>
                    <td className="text-ink2">{pod.last_exit ? `${pod.last_exit.reason}, code ${pod.last_exit.exit_code}` : "—"}</td>
                    <td className="tabular whitespace-nowrap text-ink2">{formatTime(pod.started_at)}</td>
                  </tr>
                );
              })}
            </Table>
          </Card>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card title="Deployments">
              <Table headers={["Deployment", "Ready", "State"]}>
                {data.deployments.map((d) => (
                  <tr key={d.name}>
                    <td className="font-medium">{d.name}</td>
                    <td className="tabular">{d.ready_replicas} / {d.replicas}</td>
                    <td><Status tone={d.ready_replicas >= d.replicas ? "good" : "critical"} label={d.ready_replicas >= d.replicas ? "Available" : "Degraded"} /></td>
                  </tr>
                ))}
              </Table>
              <h3 className="mb-2 mt-5 text-xs font-medium text-ink2">Service dependencies</h3>
              <ul className="space-y-1 text-sm">
                {Object.entries(data.topology).map(([service, deps]) => (
                  <li key={service}><span className="font-medium">{service}</span> <span className="text-ink2">{deps.length ? `→ ${deps.join(", ")}` : "(no dependencies)"}</span></li>
                ))}
              </ul>
            </Card>
            <Card title="Recent events">
              {events.data?.length ? (
                <div className="max-h-96 overflow-y-auto">
                  <Table headers={["Time", "Service", "Event"]}>
                    {events.data.map((event, index) => (
                      <tr key={`${event.time}-${index}`}>
                        <td className="tabular whitespace-nowrap text-ink2">{formatTime(event.time)}</td>
                        <td className="font-medium">{event.service}</td>
                        <td><span className={event.type === "Warning" ? "font-medium" : ""}>{event.reason}</span> <span className="text-ink2">{event.message}</span></td>
                      </tr>
                    ))}
                  </Table>
                </div>
              ) : events.error ? <Unavailable message={events.error} /> : events.data ? <Empty>No recent events.</Empty> : <Loading />}
            </Card>
          </div>
        </>
      )}
    </>
  );
}
