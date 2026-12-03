import { FlaskConical, Square } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Button, Card, Empty, ErrorBanner, Loading, Notice, PageHeader, Status, Table, Unavailable, formatDuration, formatTime, humanise } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, getUser } from "../services/api";
import type { FaultRun, LabStatus, Scenario } from "../types";

const RUN_TONES: Record<string, "good" | "critical" | "serious" | "neutral"> = {
  detected: "good",
  clean: "good",
  running: "neutral",
  missed: "critical",
  false_positive: "critical",
  invalid: "serious",
  failed: "serious",
};

export function FaultLab() {
  const canWrite = getUser()?.role !== "viewer";
  const scenarios = usePoll(() => api.get<Scenario[]>("/faults/scenarios"), null);
  const status = usePoll(() => api.get<LabStatus>("/faults/status"), 3000);
  const runs = usePoll(() => api.get<FaultRun[]>("/faults/runs?limit=50"), 5000);
  const [chosen, setChosen] = useState<string[]>([]);
  const [repeats, setRepeats] = useState(1);
  const [error, setError] = useState<string | null>(null);
  const running = status.data?.running ?? false;

  function toggle(id: string) {
    setChosen((list) => (list.includes(id) ? list.filter((item) => item !== id) : [...list, id]));
  }

  async function start() {
    setError(null);
    try {
      await api.post("/faults/run", { scenarios: chosen, repeats });
      await status.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start");
    }
  }

  return (
    <>
      <PageHeader title="Fault lab" subtitle="Break things on purpose, then check whether the platform finds the cause" />
      <ErrorBanner message={error || scenarios.error || status.error || runs.error} />
      <Notice>Faults affect only this project's sample services. On Kubernetes, the lab refuses every context except <code>rootcause</code>. Each experiment takes a few minutes, because the system must be healthy before and after.</Notice>

      {running && (
        <div role="status" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-accent bg-surface p-4">
          <div>
            <div className="font-medium">Experiment {status.data?.index} of {status.data?.total}: {status.data?.current ? humanise(status.data.current) : ""}</div>
            <div className="text-ink2">{status.data?.phase}</div>
          </div>
          {canWrite && <Button onClick={() => api.post("/faults/stop")}><Square size={14} aria-hidden /> Stop after this one</Button>}
        </div>
      )}

      <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card title="Scenarios" action={<button type="button" className="text-xs text-ink2 hover:underline" onClick={() => setChosen(chosen.length ? [] : (scenarios.data ?? []).map((s) => s.id))}>{chosen.length ? "Clear" : "Select all"}</button>}>
          {!scenarios.data ? (scenarios.error ? <Unavailable /> : <Loading />) : (
            <ul className="space-y-1">
              {scenarios.data.map((scenario) => (
                <li key={scenario.id}>
                  <label className="flex cursor-pointer items-start gap-2 rounded px-1 py-1 hover:bg-raised">
                    <input type="checkbox" className="mt-1" checked={chosen.includes(scenario.id)} onChange={() => toggle(scenario.id)} />
                    <span><span className="font-medium">{scenario.label}</span><span className="block text-xs text-ink2">{scenario.description}{scenario.expected_cause ? ` Expected cause: ${humanise(scenario.expected_cause)}.` : ""}</span></span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Run">
          <label className="mb-3 block"><span className="mb-1 block text-xs font-medium text-ink2">Repeat each scenario</span><input type="number" min={1} max={10} value={repeats} onChange={(e) => setRepeats(Number(e.target.value))} className="w-24" /></label>
          <p className="mb-3 text-sm text-ink2">{chosen.length * repeats} experiment{chosen.length * repeats === 1 ? "" : "s"} selected.</p>
          {canWrite ? <Button variant="primary" disabled={!chosen.length || running} onClick={start}><FlaskConical size={14} aria-hidden /> Start experiments</Button> : <p className="text-ink2">Engineers and admins can run experiments.</p>}
        </Card>
      </div>

      <Card title="Recent experiments">
        {runs.loading && !runs.data ? <Loading /> : runs.data?.length ? (
          <Table headers={["Scenario", "Runtime", "Result", "Detection delay", "Started", "Incident"]}>
            {runs.data.map((run) => (
              <tr key={run.id}>
                <td className="font-medium">{humanise(run.scenario)}</td>
                <td className="text-ink2">{run.runtime}</td>
                <td><Status tone={RUN_TONES[run.status] ?? "neutral"} label={humanise(run.status)} /></td>
                <td className="tabular">{formatDuration(run.detection_delay_s)}</td>
                <td className="tabular whitespace-nowrap text-ink2">{formatTime(run.injected_at)}</td>
                <td>{run.incident_id ? <Link className="hover:underline" to={`/incidents/${run.incident_id}`}>Open</Link> : "—"}</td>
              </tr>
            ))}
          </Table>
        ) : runs.error ? <Unavailable /> : <Empty>No experiments yet.</Empty>}
      </Card>
    </>
  );
}
