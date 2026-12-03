import { useEffect, useState, type FormEvent } from "react";
import { Button, Card, ErrorBanner, Loading, PageHeader, Status, Table, Unavailable, formatTime, humanise } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, getUser } from "../services/api";
import type { AuditEntry, SystemStatus, Thresholds } from "../types";

const FIELDS: { key: keyof Thresholds; label: string; hint: string; step: string }[] = [
  { key: "cpu_percent", label: "CPU, percent of one core", hint: "One-minute average", step: "1" },
  { key: "memory_percent", label: "Memory, percent of limit", hint: "", step: "1" },
  { key: "error_ratio", label: "5xx ratio (0 to 1)", hint: "0.2 means 20% of requests", step: "0.01" },
  { key: "latency_seconds", label: "p95 latency, seconds", hint: "", step: "0.05" },
  { key: "restart_delta", label: "Restarts between polls", hint: "", step: "1" },
  { key: "host_cpu_percent", label: "Host CPU considered busy, percent", hint: "Latency alarms wait while the host is busy", step: "1" },
  { key: "host_memory_min_mb", label: "Host memory considered low, MB", hint: "", step: "50" },
];

function setTheme(theme: string) {
  try {
    if (theme === "system") {
      localStorage.removeItem("rootcause.theme");
      document.documentElement.removeAttribute("data-theme");
    } else {
      localStorage.setItem("rootcause.theme", theme);
      document.documentElement.setAttribute("data-theme", theme);
    }
  } catch {
    document.documentElement.setAttribute("data-theme", theme);
  }
}

export function Settings() {
  const user = getUser();
  const canWrite = user?.role !== "viewer";
  const thresholds = usePoll(() => api.get<Thresholds>("/settings/thresholds"), null);
  const system = usePoll(() => api.get<SystemStatus>("/system/status"), 10000);
  const audit = usePoll(() => (user?.role === "admin" ? api.get<AuditEntry[]>("/audit?limit=50") : Promise.resolve([] as AuditEntry[])), 20000);
  const [form, setForm] = useState<Thresholds | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (thresholds.data) setForm(thresholds.data);
  }, [thresholds.data]);

  async function save(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setSaved(false);
    setError(null);
    try {
      setForm(await api.put<Thresholds>("/settings/thresholds", form));
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(false);
    }
  }

  const llm = system.data?.llm;
  return (
    <>
      <PageHeader title="Settings" subtitle="Detection thresholds, system state and audit trail" />
      <ErrorBanner message={error || thresholds.error || system.error || audit.error} />
      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card title="Detection thresholds">
          {!form ? (thresholds.error ? <Unavailable /> : <Loading />) : (
            <form onSubmit={save} className="space-y-3">
              {FIELDS.map((field) => (
                <label key={field.key} className="block">
                  <span className="mb-1 block text-xs font-medium text-ink2">{field.label}{field.hint ? ` · ${field.hint}` : ""}</span>
                  <input type="number" step={field.step} min="0" disabled={!canWrite} className="w-32" value={form[field.key]} onChange={(e) => setForm({ ...form, [field.key]: Number(e.target.value) })} />
                </label>
              ))}
              {canWrite && <div className="flex items-center gap-3"><Button type="submit" variant="primary" busy={saving}>Save</Button>{saved && <span role="status" className="text-sm text-ink2">Saved. Applies from the next poll.</span>}</div>}
            </form>
          )}
        </Card>
        <div className="space-y-4">
          <Card title="System">
            {!system.data ? (system.error ? <Unavailable /> : <Loading />) : (
              <ul className="space-y-2">
                <li className="flex justify-between">Runtime<span className="font-medium">{system.data.runtime}{system.data.kube_context ? ` (${system.data.kube_context})` : ""}</span></li>
                <li className="flex justify-between">Detection<span className="tabular text-ink2">every {system.data.detection.interval_seconds} s, last {formatTime(system.data.detection.last_poll?.time)}</span></li>
                <li className="flex items-center justify-between">Ollama<Status tone={llm?.available ? "good" : "neutral"} label={llm?.available ? "Running" : "Stopped"} /></li>
                <li className="flex justify-between">Configured model<span className="font-medium">{llm?.configured_model}</span></li>
                <li className="flex justify-between">Installed models<span className="text-ink2">{llm?.installed.map((m) => m.name).join(", ") || "None seen"}</span></li>
                <li className="flex justify-between">Loaded in memory<span className="text-ink2">{llm?.loaded.join(", ") || "None"}</span></li>
                <li className="flex justify-between">Knowledge vectors<span className="tabular">{system.data.knowledge.vectors ?? "—"}</span></li>
              </ul>
            )}
          </Card>
          <Card title="Appearance">
            <label className="flex items-center justify-between">Theme
              <select aria-label="Theme" defaultValue={(() => { try { return localStorage.getItem("rootcause.theme") ?? "system"; } catch { return "system"; } })()} onChange={(e) => setTheme(e.target.value)}>
                <option value="system">Match system</option>
                <option value="light">Light</option>
                <option value="dark">Dark</option>
              </select>
            </label>
          </Card>
        </div>
      </div>
      {user?.role === "admin" && (
        <Card title="Audit log">
          <div className="max-h-96 overflow-y-auto">
            <Table headers={["Time", "Who", "Action", "Target"]}>
              {(audit.data ?? []).map((row) => (
                <tr key={row.id}>
                  <td className="tabular whitespace-nowrap text-ink2">{formatTime(row.created_at)}</td>
                  <td className="font-medium">{row.actor}</td>
                  <td>{humanise(row.action.replace(".", ": "))}</td>
                  <td className="break-all text-ink2">{row.target ?? "—"}</td>
                </tr>
              ))}
            </Table>
          </div>
        </Card>
      )}
    </>
  );
}
