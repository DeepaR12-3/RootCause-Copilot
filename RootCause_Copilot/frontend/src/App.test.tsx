import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { Status, formatDuration, formatPercent, humanise } from "./components/ui";
import { IncidentDetail } from "./pages/IncidentDetail";
import { Incidents } from "./pages/Incidents";
import { Overview } from "./pages/Overview";

type Handler = (url: string, init?: RequestInit) => unknown;

function mockFetch(handler: Handler) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const result = handler(String(url), init);
    if (result instanceof Response) return result;
    return new Response(JSON.stringify({ data: result, error: null }), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function signIn(role: string) {
  sessionStorage.setItem("rootcause.token", "token");
  sessionStorage.setItem("rootcause.user", JSON.stringify({ username: "alice", role }));
}

const INCIDENT = {
  id: "i1", title: "Database connection failures on payment", type: "x", severity: "critical", status: "open", service_name: "payment",
  affected_services: ["payment"], signals: [], detected_at: "2026-11-01T10:00:00Z", resolved_at: null, evidence_collected_at: "2026-11-01T10:00:20Z",
  validated_for_kb: false, evidence_count: 1, diagnoses: [{ id: "d1", mode: "rules", status: "done", model_name: null, undetermined: false, summary: "Most likely cause: database down", llm_status: null, duration_ms: 40, created_at: "2026-11-01T10:00:21Z", error: null }],
};

const EVIDENCE = { id: "e1", incident_id: "i1", source: "logs", evidence_type: "error_logs", service_name: "payment", observed_at: "2026-11-01T10:00:00Z", severity: "warning", description: "connection refused", content: "", metadata: {} };

function diagnosis(overrides = {}) {
  return {
    ...INCIDENT.diagnoses[0],
    facts: [{ text: "Pod shop-db: status Stopped", evidence_id: "e1", source: "kubernetes" }],
    inferences: ["payment depends on shop-db"],
    validator_report: { removed_citations: ["E99"] },
    related_guide_section: null,
    hypotheses: [{
      id: "h1", rank: 1, cause_category: "db_unavailable", cause_label: "Database unavailable", title: "The shop database is unavailable", explanation: "Connections are refused.",
      support_level: "strong", origin: "rules", supporting_evidence: [EVIDENCE], conflicting_evidence: [], documents: [],
      actions: [{ id: "a1", action_type: "restart_deployment", target: "shop-db", parameters: {}, risk: "medium", explanation: "Restart it", status: "proposed", result: null }],
    }],
    ...overrides,
  };
}

function renderDetail(handler: Handler) {
  mockFetch(handler);
  return render(
    <MemoryRouter initialEntries={["/incidents/i1"]}>
      <Routes><Route path="/incidents/:id" element={<IncidentDetail />} /></Routes>
    </MemoryRouter>,
  );
}

function incidentApi(diagnosisBody: unknown = diagnosis(), extra: Handler = () => null): Handler {
  return (url, init) => {
    const other = extra(url, init);
    if (other) return other;
    if (url.includes("/diagnoses/")) return diagnosisBody;
    if (url.includes("/timeline")) return [];
    if (url.includes("/evidence")) return [EVIDENCE];
    return INCIDENT;
  };
}

describe("RootCause dashboard", () => {
  beforeEach(() => {
    sessionStorage.clear();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows the related guide section apart from the explanation, and no model citations", async () => {
    signIn("engineer");
    const body = diagnosis({
      related_guide_section: { chunk_id: 7, title: "Database connection failures", heading: "Symptoms", source: "doc.md" },
      validator_report: { removed_citations: ["E99", "D2"], rejected_documents: [{ citation: "D2", reason: "section does not fit the cited cause" }] },
    });
    body.hypotheses[0].documents = [{ chunk_id: 9, title: "Guide the model picked", source: "other.md", heading: "Causes", text: "t" }] as never;
    renderDetail(incidentApi(body));

    const panel = (await screen.findByRole("heading", { name: "Related Guide Section" })).closest("section") as HTMLElement;
    expect(panel).toHaveTextContent("Database connection failures › Symptoms");
    expect(panel).toHaveTextContent("it does not confirm the root cause");
    expect(panel).not.toHaveTextContent("Connections are refused.");
    expect(panel.textContent).not.toMatch(/\bAI\b|citation|cited/i);
    expect(screen.getByText("Connections are refused.")).toBeInTheDocument();
    expect(screen.queryByText(/Documents cited by the model/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Guide the model picked/)).not.toBeInTheDocument();
    expect(screen.getByText(/Citations rejected/)).toHaveTextContent(/E99$/);
  });

  it("keeps the chosen analysis when an earlier one finishes loading later", async () => {
    signIn("engineer");
    let release = () => {};
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const second = { ...INCIDENT.diagnoses[0], id: "d2", summary: "Rules only result" };
    const body = (data: unknown) => new Response(JSON.stringify({ data, error: null }), { status: 200 });
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.includes("/diagnoses/d1")) {
        await gate;
        return body(diagnosis({ summary: "Combined result", related_guide_section: { chunk_id: 7, title: "Guide", heading: "Section", source: "doc.md" } }));
      }
      if (url.includes("/diagnoses/d2")) return body(diagnosis(second));
      return body({ ...INCIDENT, diagnoses: [INCIDENT.diagnoses[0], second] });
    }));
    render(
      <MemoryRouter initialEntries={["/incidents/i1"]}>
        <Routes><Route path="/incidents/:id" element={<IncidentDetail />} /></Routes>
      </MemoryRouter>,
    );

    await userEvent.selectOptions(await screen.findByLabelText("Choose analysis"), "d2");
    await screen.findByText("Rules only result");
    release();
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(screen.getByText("Rules only result")).toBeInTheDocument();
    expect(screen.queryByText("Related Guide Section")).not.toBeInTheDocument();
  });

  it("leaves the related guide section out when there is none", async () => {
    signIn("engineer");
    renderDetail(incidentApi());
    await screen.findByText("Connections are refused.");
    expect(screen.queryByText("Related Guide Section")).not.toBeInTheDocument();
  });

  it("sends a signed-out user to the login page", async () => {
    window.history.pushState({}, "", "/incidents");
    mockFetch(() => null);
    render(<App />);
    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows the server's message when login fails", async () => {
    window.history.pushState({}, "", "/login");
    mockFetch(() => new Response(JSON.stringify({ data: null, error: { message: "Incorrect username or password" } }), { status: 401 }));
    render(<App />);
    await userEvent.type(screen.getByLabelText("Username"), "alice");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect username or password");
  });

  it("separates facts, inferences and ranked hypotheses", async () => {
    signIn("engineer");
    renderDetail(incidentApi());
    expect(await screen.findByText("Pod shop-db: status Stopped")).toBeInTheDocument();
    expect(screen.getByText("Confirmed facts")).toBeInTheDocument();
    expect(screen.getByText("Inferences")).toBeInTheDocument();
    expect(screen.getByText("The shop database is unavailable")).toBeInTheDocument();
    expect(screen.getByText("strong evidence")).toBeInTheDocument();
    expect(screen.getByText(/Citations rejected.*E99/)).toBeInTheDocument();
  });

  it("shows verified remediation recovery without implying a live run was successful before health checks", async () => {
    signIn("engineer");
    const body = diagnosis({
      hypotheses: [{
        id: "h1", rank: 1, cause_category: "db_unavailable", cause_label: "Database unavailable", title: "The shop database is unavailable", explanation: "Connections are refused.",
        support_level: "strong", origin: "rules", supporting_evidence: [EVIDENCE], conflicting_evidence: [], documents: [],
        actions: [{ id: "a1", action_type: "restart_deployment", target: "shop-db", parameters: {}, risk: "medium", explanation: "Restart it", status: "verified", result: { verification: { status: "verified", message: "Recovery verified by the runtime" } } }],
      }],
    });
    renderDetail(incidentApi(body));
    expect(await screen.findByText("Verified")).toBeInTheDocument();
    expect(screen.getAllByText(/Recovery verified by the runtime/i).length).toBeGreaterThan(0);
  });

  it("never shows a confidence percentage", async () => {
    signIn("engineer");
    const { container } = renderDetail(incidentApi());
    await screen.findByText("The shop database is unavailable");
    expect(container.textContent).not.toMatch(/\d+\s?%/);
  });

  it("says so plainly when the cause is undetermined", async () => {
    signIn("engineer");
    renderDetail(incidentApi(diagnosis({ undetermined: true, hypotheses: [], summary: "The root cause cannot yet be determined from the available evidence." })));
    expect(await screen.findByText(/cannot yet be determined/)).toBeInTheDocument();
    expect(screen.getByText("Undetermined")).toBeInTheDocument();
  });

  it("requires approval and then a confirmation before executing", async () => {
    signIn("engineer");
    const posted: string[] = [];
    let state = "proposed";
    renderDetail(incidentApi(diagnosis(), (url, init) => {
      if (init?.method !== "POST") return null;
      posted.push(url);
      state = url.endsWith("approve") ? "approved" : "executed";
      return { id: "a1", action_type: "restart_deployment", target: "shop-db", parameters: {}, risk: "medium", explanation: "Restart it", status: state, result: null };
    }));
    await screen.findByText("The shop database is unavailable");
    expect(screen.queryByRole("button", { name: /execute/i })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Approve/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Execute/ }));
    expect(posted.filter((url) => url.endsWith("execute"))).toHaveLength(0);
    await userEvent.click(await screen.findByRole("button", { name: "Yes, execute" }));
    await waitFor(() => expect(posted.filter((url) => url.endsWith("execute"))).toHaveLength(1));
  });

  it("hides remediation and analysis controls from viewers", async () => {
    signIn("viewer");
    renderDetail(incidentApi());
    await screen.findByText("The shop database is unavailable");
    for (const name of [/Approve/, /Reject/, /Dry run/, /Run AI analysis/]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
  });

  it("shows an error instead of a blank page when the API fails", async () => {
    signIn("engineer");
    renderDetail(() => new Response(JSON.stringify({ data: null, error: { message: "supervisor: unavailable" } }), { status: 503 }));
    expect(await screen.findByRole("alert")).toHaveTextContent("supervisor: unavailable");
  });

  it("does not claim the list is empty when the request failed", async () => {
    mockFetch(() => new Response(JSON.stringify({ data: null, error: { message: "database: unavailable" } }), { status: 503 }));
    render(<MemoryRouter><Incidents status="resolved" /></MemoryRouter>);
    expect(await screen.findByRole("alert")).toHaveTextContent("database: unavailable");
    expect(screen.queryByText(/No resolved incidents/)).not.toBeInTheDocument();
    expect(screen.getByText(/Could not load this/)).toBeInTheDocument();
  });

  it("shows the empty message when the request succeeded with nothing", async () => {
    mockFetch(() => ({ total: 0, items: [] }));
    render(<MemoryRouter><Incidents status="resolved" /></MemoryRouter>);
    expect(await screen.findByText(/No resolved incidents/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not report zero open incidents on the overview when that request failed", async () => {
    mockFetch((url) => {
      if (url.includes("/incidents?")) return new Response(JSON.stringify({ data: null, error: { message: "database: unavailable" } }), { status: 503 });
      if (url.includes("/system/status")) return new Response(JSON.stringify({ data: null, error: { message: "status: unavailable" } }), { status: 503 });
      if (url.includes("/cluster/overview")) return { healthy_pods: 1, total_pods: 1, runtime: "local", pods: [], metrics: {} };
      return { open_total: 0, open_by_severity: { critical: 0 }, resolved_7d: 0, mean_time_to_resolve_seconds: null, trend: [] };
    });
    render(<MemoryRouter><Overview /></MemoryRouter>);
    expect(await screen.findByText(/Could not load this: database: unavailable/)).toBeInTheDocument();
    expect(screen.queryByText("No open incidents.")).not.toBeInTheDocument();
    expect(await screen.findByText(/Could not load this: status: unavailable/)).toBeInTheDocument();
  });

  it("explains an unreachable backend in plain words", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    render(<MemoryRouter><Incidents status="open" /></MemoryRouter>);
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the backend");
  });
});

describe("display helpers", () => {
  it("formats durations and percentages, and shows a dash for missing values", () => {
    expect(formatDuration(5)).toBe("5.0 s");
    expect(formatDuration(125)).toBe("2 min 5 s");
    expect(formatDuration(null)).toBe("—");
    expect(formatPercent(0.25)).toBe("25%");
    expect(formatPercent(null)).toBe("—");
  });

  it("keeps acronyms in capitals, without touching other words", () => {
    expect(humanise("llm")).toBe("LLM");
    expect(humanise("cpu_saturation")).toBe("CPU saturation");
    expect(humanise("db_unavailable")).toBe("DB unavailable");
    expect(humanise("http_500")).toBe("HTTP 500");
    expect(humanise("combined (llama3.2:1b v2)")).toBe("Combined (llama3.2:1b v2)");
    expect(humanise("pod_terminated")).toBe("Pod terminated");
  });

  it("gives a status a word as well as a colour", () => {
    render(<Status tone="critical" label="Down" />);
    expect(screen.getByText("Down")).toBeInTheDocument();
  });
});
