import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import { Card, Empty, ErrorBanner, Loading, PageHeader, PodStatus, SeverityBadge, StatTile, Status, Table, Unavailable, formatDuration, formatPercent, formatTime } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";
import type { ClusterOverview, Incident, OverviewStats, SystemStatus } from "../types";

export function Overview() {
  const stats = usePoll(() => api.get<OverviewStats>("/stats/overview"), 10000);
  const cluster = usePoll(() => api.get<ClusterOverview>("/cluster/overview"), 10000);
  const system = usePoll(() => api.get<SystemStatus>("/system/status"), 20000);
  const incidents = usePoll(() => api.get<{ items: Incident[] }>("/incidents?status=open&limit=5"), 10000);

  return (
    <>
      <PageHeader title="Overview" subtitle="Current health of the monitored application" />
      <ErrorBanner message={stats.error || cluster.error || incidents.error || system.error} />
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Open incidents" value={stats.data?.open_total ?? "—"} hint={`${stats.data?.open_by_severity.critical ?? 0} critical`} />
        <StatTile label="Healthy components" value={cluster.data ? `${cluster.data.healthy_pods} / ${cluster.data.total_pods}` : "—"} hint={cluster.data ? `Runtime: ${cluster.data.runtime}` : undefined} />
        <StatTile label="Resolved, last 7 days" value={stats.data?.resolved_7d ?? "—"} />
        <StatTile label="Mean time to resolve" value={formatDuration(stats.data?.mean_time_to_resolve_seconds)} hint="Last 7 days" />
      </div>

      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card title="Open incidents" className="lg:col-span-2" action={<Link to="/incidents" className="text-xs text-ink2 hover:underline">View all</Link>}>
          {incidents.loading && !incidents.data ? <Loading /> : incidents.data?.items.length ? (
            <Table headers={["Severity", "Incident", "Detected"]}>
              {incidents.data.items.map((incident) => (
                <tr key={incident.id}>
                  <td><SeverityBadge severity={incident.severity} /></td>
                  <td><Link className="font-medium hover:underline" to={`/incidents/${incident.id}`}>{incident.title}</Link></td>
                  <td className="tabular whitespace-nowrap text-ink2">{formatTime(incident.detected_at)}</td>
                </tr>
              ))}
            </Table>
          ) : incidents.error ? <Unavailable message={incidents.error} /> : <Empty>No open incidents.</Empty>}
        </Card>

        <Card title="Platform components">
          {system.data ? (
            <ul className="space-y-2">
              {Object.entries(system.data.components).map(([name, ok]) => (
                <li key={name} className="flex items-center justify-between capitalize">{name}<Status tone={ok ? "good" : "critical"} label={ok ? "Up" : "Down"} /></li>
              ))}
              <li className="flex items-center justify-between">Local LLM<Status tone={system.data.llm.available ? "good" : "neutral"} label={system.data.llm.available ? (system.data.llm.loaded.length ? "Loaded" : "Idle") : "Stopped"} /></li>
              <li className="flex items-center justify-between">Detection<Status tone={system.data.detection.paused_for_analysis ? "warning" : "good"} label={system.data.detection.paused_for_analysis ? "Paused for analysis" : "Running"} /></li>
            </ul>
          ) : system.error ? <Unavailable message={system.error} /> : <Loading />}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card title="Services" className="lg:col-span-2">
          {cluster.data ? (
            <Table headers={["Service", "State", "Restarts", "Requests/s", "Errors", "p95 latency"]}>
              {cluster.data.pods.filter((pod) => pod.service !== "traffic-generator").map((pod) => {
                const metric = cluster.data?.metrics[pod.service];
                return (
                  <tr key={pod.name}>
                    <td className="font-medium">{pod.service}</td>
                    <td><PodStatus status={pod.status} ready={pod.ready} /></td>
                    <td className="tabular">{pod.restart_count}</td>
                    <td className="tabular">{metric?.request_rate?.toFixed(2) ?? "—"}</td>
                    <td className="tabular">{formatPercent(metric?.error_ratio, 1)}</td>
                    <td className="tabular">{metric?.latency_p95 != null ? `${(metric.latency_p95 * 1000).toFixed(0)} ms` : "—"}</td>
                  </tr>
                );
              })}
            </Table>
          ) : cluster.error ? <Unavailable message={cluster.error} /> : <Loading />}
        </Card>

        <Card title="Incidents per day, last 7 days">
          {stats.data?.trend.length ? (
            <>
              <ResponsiveContainer width="100%" height={180}>
                <BarChart data={stats.data.trend} margin={{ top: 4, right: 4, bottom: 0, left: -20 }}>
                  <CartesianGrid stroke="var(--grid)" vertical={false} />
                  <XAxis dataKey="day" tickFormatter={(day: string) => day.slice(5)} stroke="var(--axis)" tick={{ fill: "var(--muted)", fontSize: 11 }} tickLine={false} />
                  <YAxis allowDecimals={false} stroke="var(--axis)" tick={{ fill: "var(--muted)", fontSize: 11 }} tickLine={false} axisLine={false} />
                  <Tooltip cursor={{ fill: "var(--raised)" }} contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 6, fontSize: 12, color: "var(--ink)" }} />
                  <Bar dataKey="critical" stackId="s" fill="var(--critical)" stroke="var(--surface)" strokeWidth={2} isAnimationActive={false} />
                  <Bar dataKey="warning" stackId="s" fill="var(--warning)" stroke="var(--surface)" strokeWidth={2} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
              <ul className="mt-2 flex gap-4 text-xs text-ink2" aria-label="Legend">
                <li className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-critical" aria-hidden />critical</li>
                <li className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-warning" aria-hidden />warning</li>
              </ul>
            </>
          ) : stats.error ? <Unavailable message={stats.error} /> : <Empty>No incidents in the last 7 days.</Empty>}
        </Card>
      </div>
    </>
  );
}
