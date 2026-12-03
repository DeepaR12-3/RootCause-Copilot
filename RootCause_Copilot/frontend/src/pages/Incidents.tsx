import { useState } from "react";
import { Link } from "react-router-dom";
import { Card, Empty, ErrorBanner, Loading, PageHeader, SeverityBadge, Status, Table, Unavailable, formatDuration, formatTime } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api } from "../services/api";
import type { Incident } from "../types";

export function Incidents({ status }: { status: "open" | "resolved" }) {
  const [query, setQuery] = useState("");
  const [severity, setSeverity] = useState("");
  const params = new URLSearchParams({ status, limit: "100" });
  if (query) params.set("q", query);
  if (severity) params.set("severity", severity);
  const { data, error, loading } = usePoll(() => api.get<{ total: number; items: Incident[] }>(`/incidents?${params}`), 10000, [query, severity, status]);

  const isOpen = status === "open";
  return (
    <>
      <PageHeader title={isOpen ? "Active incidents" : "Incident history"} subtitle={isOpen ? "Incidents that have not yet recovered" : "Resolved incidents and how long they lasted"} />
      <ErrorBanner message={error} />
      <div className="mb-4 flex flex-wrap gap-2">
        <input aria-label="Search incidents" placeholder="Search title or service" value={query} onChange={(e) => setQuery(e.target.value)} className="w-64 max-w-full" />
        <select aria-label="Filter by severity" value={severity} onChange={(e) => setSeverity(e.target.value)}>
          <option value="">All severities</option>
          <option value="critical">Critical</option>
          <option value="warning">Warning</option>
          <option value="info">Info</option>
        </select>
      </div>
      <Card>
        {loading && !data ? <Loading /> : data?.items.length ? (
          <Table headers={["Severity", "Incident", "Primary service", "Affected", "Detected", isOpen ? "Evidence" : "Duration"]}>
            {data.items.map((incident) => (
              <tr key={incident.id}>
                <td><SeverityBadge severity={incident.severity} /></td>
                <td><Link className="font-medium hover:underline" to={`/incidents/${incident.id}`}>{incident.title}</Link></td>
                <td>{incident.service_name}</td>
                <td className="text-ink2">{incident.affected_services.join(", ")}</td>
                <td className="tabular whitespace-nowrap text-ink2">{formatTime(incident.detected_at)}</td>
                <td>
                  {isOpen
                    ? <Status tone={incident.evidence_collected_at ? "good" : "neutral"} label={incident.evidence_collected_at ? "Frozen" : "Collecting"} />
                    : <span className="tabular">{formatDuration(incident.resolved_at ? (new Date(incident.resolved_at).getTime() - new Date(incident.detected_at).getTime()) / 1000 : null)}</span>}
                </td>
              </tr>
            ))}
          </Table>
        ) : error ? <Unavailable /> : <Empty>{query || severity ? "No incidents match these filters." : isOpen ? "No active incidents." : "No resolved incidents yet."}</Empty>}
      </Card>
    </>
  );
}
