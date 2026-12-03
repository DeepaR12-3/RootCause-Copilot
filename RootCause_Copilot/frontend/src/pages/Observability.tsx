import { useState } from "react";
import { Link } from "react-router-dom";
import { TimeChart } from "../components/TimeChart";
import { Card, Empty, ErrorBanner, Loading, PageHeader, Status, Table, Unavailable, formatTime } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";
import type { Evidence, TraceSummary } from "../types";
import { EvidenceItem } from "./IncidentDetail";

const SERVICES = ["storefront", "inventory", "payment"];

type ChartData = { points: ({ time: number } & Record<string, number | null>)[]; query: string };

function MetricCard({ name, title, minutes, format }: { name: string; title: string; minutes: number; format: (value: number) => string }) {
  const { data, error } = usePoll(() => api.get<ChartData>(`/metrics/chart?name=${name}&minutes=${minutes}`), 15000, [name, minutes]);
  return (
    <Card title={title}>
      {error ? <p className="text-sm text-critical">{error}</p> : !data ? <Loading /> : data.points.length ? <TimeChart points={data.points} format={format} /> : <Empty>No data in this period.</Empty>}
    </Card>
  );
}

export function Metrics() {
  const [minutes, setMinutes] = useState(15);
  return (
    <>
      <PageHeader
        title="Metrics"
        subtitle="Live from Prometheus"
        action={
          <select aria-label="Time range" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            <option value={15}>Last 15 minutes</option>
            <option value={60}>Last hour</option>
            <option value={360}>Last 6 hours</option>
          </select>
        }
      />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <MetricCard name="request_rate" title="Requests per second" minutes={minutes} format={(v) => v.toFixed(1)} />
        <MetricCard name="error_ratio" title="Share of requests failing (5xx)" minutes={minutes} format={(v) => `${(v * 100).toFixed(0)}%`} />
        <MetricCard name="latency_p95" title="95th percentile latency" minutes={minutes} format={(v) => `${(v * 1000).toFixed(0)} ms`} />
        <MetricCard name="cpu_percent" title="CPU, percent of one core" minutes={minutes} format={(v) => `${v.toFixed(0)}%`} />
        <MetricCard name="memory_mb" title="Memory" minutes={minutes} format={(v) => `${v.toFixed(0)} MB`} />
      </div>
    </>
  );
}

function logLevel(line: string): { level: string; message: string; time?: string } {
  try {
    const parsed = JSON.parse(line) as { level?: string; message?: string; ts?: string; exception?: string };
    return { level: parsed.level ?? "", message: (parsed.message ?? line) + (parsed.exception ? `\n${parsed.exception}` : ""), time: parsed.ts };
  } catch {
    return { level: /error|traceback/i.test(line) ? "ERROR" : "", message: line };
  }
}

export function Logs() {
  const [service, setService] = useState("payment");
  const [previous, setPrevious] = useState(false);
  const [search, setSearch] = useState("");
  const params = new URLSearchParams({ previous: String(previous), tail: "300" });
  if (search) params.set("search", search);
  const { data, error, loading } = usePoll(() => api.get<{ lines: string[] }>(`/logs/${service}?${params}`), 5000, [service, previous, search]);
  return (
    <>
      <PageHeader title="Logs" subtitle="Read from the runtime on demand" />
      <ErrorBanner message={error} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <select aria-label="Service" value={service} onChange={(e) => setService(e.target.value)}>{SERVICES.map((s) => <option key={s}>{s}</option>)}</select>
        <input aria-label="Search logs" placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} />
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={previous} onChange={(e) => setPrevious(e.target.checked)} /> Previous container</label>
      </div>
      <Card>
        {loading && !data ? <Loading /> : data?.lines.length ? (
          <div className="max-h-[70vh] overflow-auto font-mono text-xs">
            {[...data.lines].reverse().map((line, index) => {
              const entry = logLevel(line);
              const bad = entry.level === "ERROR" || entry.level === "CRITICAL";
              return (
                <div key={index} className="flex gap-3 border-b border-line py-1">
                  <span className="tabular w-36 shrink-0 text-muted">{entry.time ? formatTime(entry.time) : ""}</span>
                  <span className={`w-16 shrink-0 ${bad ? "font-semibold text-critical" : "text-muted"}`}>{entry.level}</span>
                  <span className="min-w-0 whitespace-pre-wrap break-words">{entry.message}</span>
                </div>
              );
            })}
          </div>
        ) : error ? <Unavailable /> : <Empty>No log lines{search ? " match this search" : ""}.</Empty>}
      </Card>
    </>
  );
}

function Waterfall({ traceId }: { traceId: string }) {
  const { data, error } = usePoll(() => api.get<TraceSummary>(`/traces/${traceId}`), null, [traceId]);
  if (error) return <p className="text-sm text-critical">{error}</p>;
  if (!data?.spans) return <Loading />;
  const start = data.start;
  const total = Math.max(data.duration_ms, 1);
  return (
    <ul className="space-y-1.5">
      {data.spans.map((span) => {
        const left = ((span.start - start) * 1000 / total) * 100;
        const width = Math.max(((span.end - span.start) * 1000 / total) * 100, 0.5);
        return (
          <li key={span.span_id} className="grid grid-cols-[minmax(0,14rem)_1fr_4rem] items-center gap-2 text-xs">
            <span className="truncate" title={`${span.service}: ${span.name}`}><span className="font-medium">{span.service}</span> {span.name}</span>
            <span className="relative h-3 rounded bg-raised" title={span.status_message ?? undefined}>
              <span className={`absolute inset-y-0 rounded ${span.error ? "bg-critical" : "bg-accent"}`} style={{ left: `${left}%`, width: `${width}%` }} />
            </span>
            <span className="tabular text-right text-ink2">{((span.end - span.start) * 1000).toFixed(0)} ms</span>
          </li>
        );
      })}
    </ul>
  );
}

export function Traces() {
  const [service, setService] = useState("");
  const [errorsOnly, setErrorsOnly] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const params = new URLSearchParams({ minutes: "30", errors_only: String(errorsOnly), limit: "40" });
  if (service) params.set("service", service);
  const { data, error, loading } = usePoll(() => api.get<TraceSummary[]>(`/traces?${params}`), 15000, [service, errorsOnly]);
  return (
    <>
      <PageHeader title="Traces" subtitle="The path of one request through the services" />
      <ErrorBanner message={error} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <select aria-label="Service" value={service} onChange={(e) => setService(e.target.value)}>
          <option value="">All services</option>
          {SERVICES.map((s) => <option key={s}>{s}</option>)}
        </select>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={errorsOnly} onChange={(e) => setErrorsOnly(e.target.checked)} /> Errors only</label>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card title="Recent traces">
          {loading && !data ? <Loading /> : data?.length ? (
            <div className="max-h-[65vh] overflow-y-auto">
              <Table headers={["Request", "Duration", "Spans", "Result", "Time"]}>
                {data.map((trace) => (
                  <tr key={trace.trace_id} className={selected === trace.trace_id ? "bg-raised" : ""}>
                    <td><button type="button" className="text-left font-medium hover:underline" onClick={() => setSelected(trace.trace_id)}>{trace.root}</button></td>
                    <td className="tabular">{trace.duration_ms.toFixed(0)} ms</td>
                    <td className="tabular">{trace.span_count}</td>
                    <td><Status tone={trace.error ? "critical" : "good"} label={trace.error ? "Error" : "OK"} /></td>
                    <td className="tabular whitespace-nowrap text-ink2">{formatTime(trace.start)}</td>
                  </tr>
                ))}
              </Table>
            </div>
          ) : error ? <Unavailable /> : <Empty>No traces in the last 30 minutes.</Empty>}
        </Card>
        <Card title="Trace detail">{selected ? <Waterfall traceId={selected} /> : <Empty>Select a trace to see its timeline.</Empty>}</Card>
      </div>
    </>
  );
}

export function EvidenceExplorer() {
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("");
  const [service, setService] = useState("");
  const params = new URLSearchParams({ limit: "100" });
  if (query) params.set("q", query);
  if (source) params.set("source", source);
  if (service) params.set("service", service);
  const { data, error, loading } = usePoll(() => api.get<Evidence[]>(`/evidence?${params}`), null, [query, source, service]);
  return (
    <>
      <PageHeader title="Evidence explorer" subtitle="Search all evidence captured across incidents" />
      <ErrorBanner message={error} />
      <div className="mb-4 flex flex-wrap gap-2">
        <input aria-label="Search evidence" placeholder="Search text, such as OOM or timeout" value={query} onChange={(e) => setQuery(e.target.value)} className="w-72 max-w-full" />
        <select aria-label="Source" value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">All sources</option>
          {["kubernetes", "logs", "prometheus", "traces", "topology", "history", "collector"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select aria-label="Service" value={service} onChange={(e) => setService(e.target.value)}>
          <option value="">All services</option>
          {[...SERVICES, "shop-db"].map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      {loading && !data ? <Loading /> : data?.length ? (
        <div className="space-y-1.5">
          {data.map((item) => (
            <div key={item.id}>
              <EvidenceItem item={item} />
              <Link to={`/incidents/${item.incident_id}`} className="ml-3 text-xs text-ink2 hover:underline">Open incident</Link>
            </div>
          ))}
        </div>
      ) : <Card>{error ? <Unavailable /> : <Empty>No evidence matches. Evidence appears here once an incident is detected.</Empty>}</Card>}
    </>
  );
}
