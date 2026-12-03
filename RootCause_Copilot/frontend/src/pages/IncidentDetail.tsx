import { ArrowLeft, BookOpen, Brain, CheckCircle2, Eye, FileSearch, Play, ThumbsDown, ThumbsUp } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Button, Card, Empty, ErrorBanner, Loading, Notice, SeverityBadge, Status, SupportBadge, Unavailable, formatTime, humanise } from "../components/ui";
import { usePoll } from "../hooks/usePoll";
import { api, getUser } from "../services/api";
import type { Diagnosis, Evidence, Hypothesis, Incident, RemediationAction } from "../types";

type TimelineEntry = { time: string; kind: string; text: string };

export function EvidenceItem({ item }: { item: Evidence }) {
  return (
    <details className="rounded-md border border-line bg-page/40 px-3 py-2">
      <summary className="cursor-pointer text-sm">
        <span className="mr-2 rounded bg-raised px-1.5 py-0.5 text-xs text-ink2">{item.source}</span>
        <span className="font-medium">{item.service_name}</span> <span className="text-ink2">{item.description}</span>
      </summary>
      <div className="mt-2 text-xs text-ink2">{item.evidence_type} · {formatTime(item.observed_at)} · severity {item.severity}</div>
      {item.content && <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap break-all rounded bg-raised p-2 text-xs">{item.content}</pre>}
    </details>
  );
}

function ActionRow({ action, canWrite, onChange }: { action: RemediationAction; canWrite: boolean; onChange: (next: RemediationAction) => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<Record<string, unknown> | null>(null);
  const [confirming, setConfirming] = useState(false);
  const advisory = preview ? preview.would_execute === false : ["correct_configuration", "review_resource_limits", "review_network_path", "review_application_logs"].includes(action.action_type);

  async function run(step: "approve" | "reject" | "execute") {
    setBusy(step);
    setError(null);
    try {
      onChange(await api.post<RemediationAction>(`/remediation/actions/${action.id}/${step}`));
      setConfirming(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(null);
    }
  }

  async function dryRun() {
    setBusy("dry-run");
    setError(null);
    try {
      setPreview(await api.post<Record<string, unknown>>(`/remediation/actions/${action.id}/dry-run`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dry run failed");
    } finally {
      setBusy(null);
    }
  }

  const riskTone = action.risk === "high" ? "critical" : action.risk === "medium" ? "serious" : "good";
  const statusTone = action.status === "verified" ? "good" : action.status === "failed" || action.status === "rejected" ? "critical" : action.status === "approved" || action.status === "executed" ? "warning" : "neutral";
  const verification = action.result && typeof action.result === "object" && "verification" in action.result ? action.result.verification as Record<string, unknown> | undefined : undefined;
  return (
    <li className="rounded-md border border-line p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{humanise(action.action_type)}</span>
        <span className="text-ink2">on {action.target}</span>
        <Status tone={riskTone} label={`${action.risk} risk`} />
        <Status tone={statusTone} label={humanise(action.status)} />
      </div>
      <p className="mt-1 text-sm text-ink2">{action.explanation}</p>
      {error && <p role="alert" className="mt-2 text-sm text-critical">{error}</p>}
      {preview && (
        <p className="mt-2 rounded bg-raised p-2 text-xs">
          Dry run, nothing changed: {preview.would_execute ? `would run ${String(preview.action)} on ${String(preview.target)}.` : "this is advice for a person; the platform cannot run it."} {String(preview.description)}.
        </p>
      )}
      {verification && (
        <p className="mt-2 rounded bg-raised p-2 text-xs text-ink2">
          Verification: {String(verification.message ?? verification.status ?? "pending")}
        </p>
      )}
      {action.result && <pre className="mt-2 overflow-auto rounded bg-raised p-2 text-xs">{JSON.stringify(action.result, null, 2)}</pre>}
      {canWrite && (
        <div className="mt-2 flex flex-wrap gap-2">
          {action.status === "proposed" && (
            <>
              <Button onClick={dryRun} busy={busy === "dry-run"}><Eye size={14} aria-hidden /> Dry run</Button>
              {!advisory && <Button variant="primary" onClick={() => run("approve")} busy={busy === "approve"}><ThumbsUp size={14} aria-hidden /> Approve</Button>}
              <Button onClick={() => run("reject")} busy={busy === "reject"}><ThumbsDown size={14} aria-hidden /> {advisory ? "Dismiss" : "Reject"}</Button>
            </>
          )}
          {action.status === "approved" && !confirming && <Button variant="danger" onClick={() => setConfirming(true)}><Play size={14} aria-hidden /> Execute…</Button>}
          {action.status === "approved" && confirming && (
            <>
              <span className="self-center text-sm">Run {humanise(action.action_type).toLowerCase()} on {action.target} now?</span>
              <Button variant="danger" onClick={() => run("execute")} busy={busy === "execute"}>Yes, execute</Button>
              <Button onClick={() => setConfirming(false)}>Cancel</Button>
            </>
          )}
        </div>
      )}
    </li>
  );
}

function HypothesisCard({ hypothesis, canWrite }: { hypothesis: Hypothesis; canWrite: boolean }) {
  const [actions, setActions] = useState(hypothesis.actions);
  useEffect(() => setActions(hypothesis.actions), [hypothesis.actions]);
  return (
    <li className="rounded-lg border border-line p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="tabular flex h-6 w-6 items-center justify-center rounded-full bg-raised text-xs font-semibold">{hypothesis.rank}</span>
        <h3 className="font-semibold">{hypothesis.title}</h3>
        <SupportBadge level={hypothesis.support_level} />
        <span className="text-xs text-muted">from {hypothesis.origin === "llm" ? "the model" : hypothesis.origin}</span>
      </div>
      <p className="mt-2 text-sm">{hypothesis.explanation}</p>
      <h4 className="mb-1.5 mt-3 text-xs font-medium text-ink2">Supporting evidence ({hypothesis.supporting_evidence.length})</h4>
      <div className="space-y-1.5">{hypothesis.supporting_evidence.map((e) => <EvidenceItem key={e.id} item={e} />)}</div>
      {hypothesis.conflicting_evidence.length > 0 && (
        <>
          <h4 className="mb-1.5 mt-3 text-xs font-medium text-ink2">Conflicting evidence ({hypothesis.conflicting_evidence.length})</h4>
          <div className="space-y-1.5">{hypothesis.conflicting_evidence.map((e) => <EvidenceItem key={e.id} item={e} />)}</div>
        </>
      )}
      {actions.length > 0 && (
        <>
          <h4 className="mb-1.5 mt-3 text-xs font-medium text-ink2">Recommended actions</h4>
          <ul className="space-y-2">
            {actions.map((action) => <ActionRow key={action.id} action={action} canWrite={canWrite} onChange={(next) => setActions((list) => list.map((a) => (a.id === next.id ? { ...a, ...next } : a)))} />)}
          </ul>
        </>
      )}
    </li>
  );
}

function DiagnosisPanel({ diagnosisId, canWrite }: { diagnosisId: string; canWrite: boolean }) {
  const { data, error } = usePoll(() => api.get<Diagnosis>(`/diagnoses/${diagnosisId}`), null, [diagnosisId]);
  if (error) return <ErrorBanner message={error} />;
  if (!data) return <Loading />;
  const report = data.validator_report;
  const related = data.related_guide_section;
  // The dashboard no longer shows document citations from the model, so rejected ones aren't listed either.
  const rejectedDocuments = new Set(report.rejected_documents?.map((d) => d.citation));
  const removedEvidence = report.removed_citations?.filter((c) => !rejectedDocuments.has(c) && !/^D\d+$/.test(c)) ?? [];
  return (
    <div className="space-y-4">
      <div className={`rounded-md border p-3 ${data.undetermined ? "border-warning" : "border-line"}`}>
        <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-ink2">
          <span className="font-medium text-ink">{humanise(data.mode)} analysis</span>
          {data.model_name && <span>· {data.model_name}</span>}
          {data.duration_ms != null && <span>· {(data.duration_ms / 1000).toFixed(1)} s</span>}
          {data.undetermined && <Status tone="warning" label="Undetermined" />}
        </div>
        <p>{data.summary}</p>
      </div>
      {data.llm_status === "failed" && <Notice>The local model did not answer ({report.llm_error}). {data.mode === "combined" ? "This result comes from the rule engine alone." : ""}</Notice>}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div>
          <h3 className="mb-2 text-sm font-semibold">Confirmed facts</h3>
          <p className="mb-2 text-xs text-muted">Copied from collected evidence, never written by the model.</p>
          {data.facts.length ? <ul className="list-inside list-disc space-y-1 text-sm">{data.facts.map((fact) => <li key={fact.evidence_id}>{fact.text}</li>)}</ul> : <p className="text-sm text-ink2">No warning-level evidence was collected.</p>}
        </div>
        <div>
          <h3 className="mb-2 text-sm font-semibold">Inferences</h3>
          <p className="mb-2 text-xs text-muted">Reasoned from facts and the dependency graph.</p>
          {data.inferences.length ? <ul className="list-inside list-disc space-y-1 text-sm">{data.inferences.map((text) => <li key={text}>{text}</li>)}</ul> : <p className="text-sm text-ink2">None.</p>}
        </div>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold">Hypotheses, ranked</h3>
        <p className="mb-2 text-xs text-muted">Evidence support is calculated from cited evidence. It is not a probability.</p>
        {data.hypotheses.length ? (
          <ol className="space-y-3">{data.hypotheses.map((h) => <HypothesisCard key={h.id} hypothesis={h} canWrite={canWrite} />)}</ol>
        ) : <Empty>The evidence does not support any root cause yet.</Empty>}
      </div>

      {related && (
        <section aria-labelledby="related-guide-section" className="rounded-md border border-line p-3">
          <h3 id="related-guide-section" className="mb-1 text-sm font-semibold">Related Guide Section</h3>
          <p className="text-sm"><BookOpen size={13} className="mr-1 inline" aria-hidden />{related.title}{related.heading ? ` › ${related.heading}` : ""}</p>
          <p className="mt-1 text-xs text-muted">The retrieved guide section whose text is most similar to the top cause. For further reading only; it does not confirm the root cause.</p>
        </section>
      )}

      {(report.retrieved?.length || removedEvidence.length || report.removed_hypotheses?.length) ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {!!report.retrieved?.length && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Documents retrieved for this analysis</h3>
              <ul className="space-y-1 text-sm">{report.retrieved.map((d) => <li key={d.chunk_id}>{d.title}{d.heading ? ` › ${d.heading}` : ""} <span className="tabular text-xs text-muted">similarity {d.score}</span></li>)}</ul>
            </div>
          )}
          {!!(removedEvidence.length || report.removed_hypotheses?.length) && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Removed by the validator</h3>
              {!!removedEvidence.length && <p className="text-sm">Citations rejected, because they were not a valid ID for the place the model used them: {removedEvidence.join(", ")}</p>}
              {report.removed_hypotheses?.map((h, i) => <p key={i} className="text-sm">{h.cause ? humanise(h.cause) : "A hypothesis"}: {h.reason}</p>)}
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

export function IncidentDetail() {
  const { id } = useParams();
  const user = getUser();
  const canWrite = user?.role !== "viewer";
  const [tab, setTab] = useState<"analysis" | "evidence" | "timeline">("analysis");
  const [selected, setSelected] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const { data: incident, error, refresh } = usePoll(() => api.get<Incident>(`/incidents/${id}`), 5000, [id]);
  const evidence = usePoll(() => api.get<Evidence[]>(`/evidence?incident_id=${id}&limit=200`), tab === "evidence" ? 15000 : null, [id, tab]);
  const timeline = usePoll(() => api.get<TimelineEntry[]>(`/incidents/${id}/timeline`), tab === "timeline" ? 10000 : null, [id, tab]);

  const done = incident?.diagnoses?.filter((d) => d.status === "done") ?? [];
  const active = selected ?? done[0]?.id ?? null;
  const pending = incident?.diagnoses?.filter((d) => d.status === "queued" || d.status === "running") ?? [];
  const failed = incident?.diagnoses?.find((d) => d.status === "failed");

  async function analyse(mode: "combined" | "rules") {
    setActionError(null);
    try {
      await api.post(`/incidents/${id}/diagnose`, { mode });
      await refresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not start analysis");
    }
  }

  async function addToKnowledge() {
    setActionError(null);
    try {
      await api.post(`/incidents/${id}/add-to-knowledge`);
      setMessage("Added to the knowledge base.");
      await refresh();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not add to the knowledge base");
    }
  }

  if (error && !incident) return <ErrorBanner message={error} />;
  if (!incident) return <Loading />;

  return (
    <>
      <Link to={incident.status === "open" ? "/incidents" : "/history"} className="mb-3 inline-flex items-center gap-1 text-sm text-ink2 hover:underline"><ArrowLeft size={14} aria-hidden /> Back</Link>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">{incident.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-ink2">
            <SeverityBadge severity={incident.severity} />
            <Status tone={incident.status === "open" ? "serious" : "good"} label={incident.status === "open" ? "Open" : "Resolved"} />
            <span>Detected {formatTime(incident.detected_at)}</span>
            {incident.resolved_at && <span>· Resolved {formatTime(incident.resolved_at)}</span>}
            <span>· Affected: {incident.affected_services.join(", ")}</span>
          </div>
        </div>
        {canWrite && (
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" disabled={!incident.evidence_collected_at || pending.length > 0} onClick={() => analyse("combined")}><Brain size={14} aria-hidden /> Run AI analysis</Button>
            {incident.status === "resolved" && !incident.validated_for_kb && <Button onClick={addToKnowledge}><CheckCircle2 size={14} aria-hidden /> Confirm and add to knowledge base</Button>}
          </div>
        )}
      </div>
      <ErrorBanner message={actionError} />
      {message && <Notice>{message}</Notice>}
      {pending.length > 0 && <Notice>{humanise(pending[0].mode)} analysis is {pending[0].status}. On this laptop the local model can take several minutes, and detection pauses while it runs.</Notice>}
      {failed && <ErrorBanner message={`An analysis failed: ${failed.error}`} />}

      <div role="tablist" className="mb-4 flex gap-1 border-b border-line">
        {(["analysis", "evidence", "timeline"] as const).map((name) => (
          <button key={name} role="tab" type="button" aria-selected={tab === name} onClick={() => setTab(name)} className={`-mb-px border-b-2 px-3 py-2 text-sm capitalize ${tab === name ? "border-accent font-medium" : "border-transparent text-ink2 hover:text-ink"}`}>
            {name === "analysis" ? "Root cause analysis" : name === "evidence" ? `Evidence (${incident.evidence_count ?? 0})` : "Timeline"}
          </button>
        ))}
      </div>

      {tab === "analysis" && (
        <Card action={done.length > 1 ? (
          <select aria-label="Choose analysis" value={active ?? ""} onChange={(e) => setSelected(e.target.value)}>
            {done.map((d) => <option key={d.id} value={d.id}>{humanise(d.mode)}{d.model_name ? ` (${d.model_name})` : ""}, {formatTime(d.created_at)}</option>)}
          </select>
        ) : undefined} title={done.length > 1 ? "Analysis" : undefined}>
          {/* The key discards a slower earlier response when someone switches analysis. */}
          {active ? <DiagnosisPanel key={active} diagnosisId={active} canWrite={canWrite} /> : <Empty><FileSearch className="mx-auto mb-2" size={22} aria-hidden />{incident.evidence_collected_at ? "No finished analysis yet." : "Collecting evidence…"}</Empty>}
        </Card>
      )}
      {tab === "evidence" && (
        <Card>
          <p className="mb-3 text-xs text-muted">Frozen when the incident was detected. It cannot be edited, so any analysis can be repeated and checked.</p>
          {evidence.data ? <div className="space-y-1.5">{evidence.data.map((item) => <EvidenceItem key={item.id} item={item} />)}</div> : evidence.error ? <Unavailable message={evidence.error} /> : <Loading />}
        </Card>
      )}
      {tab === "timeline" && (
        <Card>
          {timeline.data ? (
            <ol className="relative ml-2 border-l border-line">
              {timeline.data.map((entry, index) => (
                <li key={index} className="mb-3 ml-4">
                  <span className="absolute -left-1 mt-1.5 h-2 w-2 rounded-full bg-accent" aria-hidden />
                  <div className="tabular text-xs text-muted">{formatTime(entry.time)} · {entry.kind}</div>
                  <div className="text-sm">{entry.text}</div>
                </li>
              ))}
            </ol>
          ) : timeline.error ? <Unavailable message={timeline.error} /> : <Loading />}
        </Card>
      )}
    </>
  );
}
