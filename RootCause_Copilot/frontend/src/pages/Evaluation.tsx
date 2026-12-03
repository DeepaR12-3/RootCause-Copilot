import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button, Card, Empty, ErrorBanner, Loading, Notice, PageHeader, StatTile, Status, Table, Unavailable, formatDuration, formatPercent, humanise } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, getUser } from "../services/api";
import type { EvaluationResult, EvaluationSummary } from "../types";

export function Evaluation() {
  const canWrite = getUser()?.role !== "viewer";
  const summary = usePoll(() => api.get<EvaluationSummary>("/evaluation/summary"), 15000);
  const results = usePoll(() => api.get<EvaluationResult[]>("/evaluation/results?limit=100"), 15000);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function reanalyse() {
    setError(null);
    try {
      const data = await api.post<{ queued: number }>("/evaluation/reanalyse", { modes: ["llm", "combined"], limit_per_scenario: 1 });
      setMessage(`Queued ${data.queued} analyses over saved evidence. No fault is injected again.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not queue");
    }
  }

  const data = summary.data;
  const columns = [...new Set(data?.per_scenario.flatMap((row) => Object.keys(row.modes)) ?? [])].sort();
  // Rule results saved before versions were recorded have no model name.
  const variant = (mode: { mode: string; model: string | null }) => mode.model || (mode.mode === "rules" ? "earlier version" : "");
  const chart = data?.modes.map((mode) => ({ name: `${humanise(mode.mode)}${variant(mode) ? ` (${variant(mode)})` : ""}`, "Top-1": mode.top1_accuracy, "Top-3": mode.top3_accuracy })) ?? [];

  return (
    <>
      <PageHeader
        title="Evaluation"
        subtitle="Calculated from stored experiments. Nothing here is typed in by hand."
        action={canWrite ? <Button onClick={reanalyse}>Run AI modes on saved evidence</Button> : undefined}
      />
      <ErrorBanner message={error || summary.error || results.error} />
      {message && <Notice>{message}</Notice>}
      {!data ? (summary.error ? <Card><Unavailable /></Card> : <Loading />) : !data.fault_runs ? <Card><Empty>No experiments yet. Run some in the Fault lab.</Empty></Card> : (
        <>
          <Notice>Runtime: <strong>{data.runtimes.join(", ")}</strong>. These are small samples from one laptop. The rules and the faults were written by the same author, so rule accuracy is optimistic for unseen failures.</Notice>
          <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Faults detected" value={`${data.detected} / ${data.fault_runs}`} hint={`${data.missed} missed`} />
            <StatTile label="Mean detection delay" value={formatDuration(data.mean_detection_delay_seconds)} hint={`Median ${formatDuration(data.median_detection_delay_seconds)}`} />
            <StatTile label="False alarms" value={`${data.false_positives} / ${data.control_runs}`} hint="Planned no-fault runs only; unplanned alarms are not counted" />
            <StatTile label="Excluded runs" value={data.invalid_or_failed} hint="Invalid or failed setup" />
          </div>

          <div className="mb-4 space-y-4">
            <Card title="Root cause accuracy by mode">
              {chart.length ? (
                <>
                  <ResponsiveContainer width="100%" height={chart.length * 44 + 30}>
                    <BarChart layout="vertical" data={chart} margin={{ top: 4, right: 16, bottom: 0, left: 0 }} barGap={2}>
                      <CartesianGrid stroke="var(--grid)" horizontal={false} />
                      <XAxis type="number" domain={[0, 1]} tickFormatter={(v: number) => `${v * 100}%`} stroke="var(--axis)" tick={{ fill: "var(--muted)", fontSize: 11 }} tickLine={false} />
                      <YAxis type="category" dataKey="name" width={150} interval={0} stroke="var(--axis)" tick={{ fill: "var(--muted)", fontSize: 11 }} tickLine={false} />
                      <Tooltip formatter={(v) => formatPercent(Number(v))} cursor={{ fill: "var(--raised)" }} contentStyle={{ background: "var(--surface)", border: "1px solid var(--line)", borderRadius: 6, fontSize: 12, color: "var(--ink)" }} />
                      <Bar dataKey="Top-1" fill="var(--series-1)" radius={[0, 4, 4, 0]} maxBarSize={14} isAnimationActive={false} />
                      <Bar dataKey="Top-3" fill="var(--series-2)" radius={[0, 4, 4, 0]} maxBarSize={14} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                  <ul className="mt-2 flex gap-4 text-xs text-ink2" aria-label="Legend">
                    <li className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: "var(--series-1)" }} aria-hidden />Top-1</li>
                    <li className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: "var(--series-2)" }} aria-hidden />Top-3</li>
                  </ul>
                </>
              ) : <Empty>No diagnoses scored yet.</Empty>}
            </Card>
            <Card title="Details by mode">
              <Table headers={["Mode", "Analysed", "Top-1", "Top-3", "Evidence relevance", "Analysis", "Injection to diagnosis"]}>
                {data.modes.map((mode) => (
                  <tr key={`${mode.mode}-${mode.model}`}>
                    <td><div className="font-medium">{humanise(mode.mode)}</div>{variant(mode) && <div className="text-xs text-muted">{variant(mode)}</div>}</td>
                    <td className="tabular">{mode.analysed}</td>
                    <td className="tabular">{mode.top1_correct}/{mode.analysed}</td>
                    <td className="tabular">{mode.top3_correct}/{mode.analysed}</td>
                    <td className="tabular">{formatPercent(mode.mean_evidence_relevance)}</td>
                    <td className="tabular">{formatDuration(mode.mean_analysis_seconds)}</td>
                    <td className="tabular">{formatDuration(mode.mean_time_to_diagnosis_seconds)}</td>
                  </tr>
                ))}
              </Table>
            </Card>
          </div>

          <Card title="By scenario" className="mb-4">
            <Table headers={["Scenario", "Injected", "Detected", ...columns.map((c) => <span key={c} className="block min-w-24 whitespace-normal">{humanise(c)}, top-1</span>)]}>
              {data.per_scenario.map((row) => (
                <tr key={row.scenario}>
                  <td className="font-medium">{humanise(row.scenario)}</td>
                  <td className="tabular">{row.injected}</td>
                  <td className="tabular">{row.detected}</td>
                  {columns.map((c) => <td key={c} className="tabular">{row.modes[c] ? `${row.modes[c].top1}/${row.modes[c].analysed}` : "—"}</td>)}
                </tr>
              ))}
            </Table>
          </Card>

          <Card title="Individual results">
            <div className="max-h-96 overflow-y-auto">
              <Table headers={["Scenario", "Mode", "Expected", "Predicted, best first", "Top-1"]}>
                {(results.data ?? []).map((row) => (
                  <tr key={row.id}>
                    <td>{humanise(row.scenario)}</td>
                    <td className="text-ink2">{humanise(row.mode)}</td>
                    <td>{humanise(row.expected_cause)}</td>
                    <td className="text-ink2">{row.predicted_causes.length ? row.predicted_causes.map(humanise).join(" → ") : "Undetermined"}</td>
                    <td><Status tone={row.top1_correct ? "good" : "critical"} label={row.top1_correct ? "Correct" : "Wrong"} /></td>
                  </tr>
                ))}
              </Table>
            </div>
          </Card>
        </>
      )}
    </>
  );
}
