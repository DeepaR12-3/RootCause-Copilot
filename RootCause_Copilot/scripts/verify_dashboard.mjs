// Browser verification of the dashboard, driving the installed Chrome (headless) with a temporary profile.
//   node scripts/verify_dashboard.mjs
// Needs: npm install --prefix .local/tools/pw playwright-core
// Writes screenshots and results.json to reports/dashboard-verification/.
// Creates one clearly labelled manual incident through the API, then resolves it, to prove the data is live.
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";

const ROOT = resolve(import.meta.dirname, "..");
const require = createRequire(join(ROOT, ".local/tools/pw/"));
const { chromium } = require("playwright-core");

const BASE = "http://127.0.0.1:8000";
const OUT = join(ROOT, "reports/dashboard-verification");
mkdirSync(OUT, { recursive: true });
const POST_FIX_BATCH = "cc1e01d4-7ce6-4a0a-93af-6b2cd0d5c715";
const env = Object.fromEntries(readFileSync(join(ROOT, ".env"), "utf8").split(/\r?\n/).filter((l) => /^[A-Z_]+=/.test(l)).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));

const startedAt = Date.now();
const results = [];
const problems ={ console: [], pageErrors: [], failedRequests: [], badResponses: [] };
let collecting = true;

function check(area, name, pass, detail = "") {
  results.push({ area, name, pass: Boolean(pass), detail: String(detail).slice(0, 300) });
  console.log(`${pass ? "PASS" : "FAIL"} [${area}] ${name}${detail ? ` :: ${String(detail).slice(0, 160)}` : ""}`);
}

const form = new URLSearchParams({ username: env.ADMIN_USERNAME || "admin", password: env.ADMIN_PASSWORD });
const token = (await (await fetch(`${BASE}/api/v1/auth/login`, { method: "POST", body: form })).json()).access_token;
async function api(path, init = {}) {
  const response = await fetch(`${BASE}/api/v1${path}`, { ...init, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...(init.headers ?? {}) } });
  return (await response.json()).data;
}

const profile = mkdtempSync(join(ROOT, ".local/temp/chrome-verify-"));
const browser = await chromium.launchPersistentContext(profile, {
  channel: "chrome",
  headless: true,
  viewport: { width: 1280, height: 590 }, // A maximized window on this laptop: 1920x1080 at 150% scaling.
  deviceScaleFactor: 1.5,
  colorScheme: "light",
});
console.log("Browser:", browser.browser()?.version() ?? "chrome", "headless");
const page = browser.pages()[0] ?? (await browser.newPage());

function watch(target) {
  target.on("console", (m) => { if (collecting && ["error", "warning"].includes(m.type())) problems.console.push(`${m.type()}: ${m.text()}`.slice(0, 300)); });
  target.on("pageerror", (e) => { if (collecting) problems.pageErrors.push(String(e).slice(0, 300)); });
  target.on("requestfailed", (r) => { if (collecting) problems.failedRequests.push(`${r.url()} ${r.failure()?.errorText}`); });
  target.on("response", (r) => { if (collecting && r.status() >= 400) problems.badResponses.push(`${r.status()} ${r.url()}`); });
}
watch(page);

const shot = (name, target = page) => target.screenshot({ path: join(OUT, `${name}.png`) });
const fullShot = (name, target = page) => target.screenshot({ path: join(OUT, `${name}.png`), fullPage: true });
const settle = (ms = 1500) => page.waitForTimeout(ms);
const text = async (target = page) => (await target.locator("body").innerText()).replace(/\s+/g, " ");
async function overflow(target = page) {
  return target.evaluate(() => {
    const root = document.documentElement;
    return root.scrollWidth - root.clientWidth;
  });
}
async function go(label, heading) {
  await page.getByRole("link", { name: label, exact: false }).first().click();
  await page.getByRole("heading", { level: 1, name: heading }).waitFor({ timeout: 15000 });
  await settle();
}
async function pageCheck(label, heading, shotName) {
  try {
    await go(label, heading);
    const over = await overflow();
    check("layout", `${heading}: no sideways page scroll at 1280x590`, over <= 0, over > 0 ? `${over}px too wide` : "");
    await shot(shotName);
    await fullShot(`${shotName}-full`);
  } catch (error) {
    check("pages", `${heading} opens`, false, error.message);
  }
}

// --- Login ---
await page.goto(`${BASE}/incidents`);
await page.getByRole("button", { name: "Sign in" }).waitFor();
check("auth", "signed-out visitor is sent to the login page", page.url().endsWith("/login"), page.url());
await shot("01-login");
await page.getByLabel("Username").fill(env.ADMIN_USERNAME || "admin");
await page.getByLabel("Password").fill("definitely-the-wrong-password");
await page.getByRole("button", { name: "Sign in" }).click();
await page.getByRole("alert").waitFor();
check("states", "wrong password shows the server's message", /Incorrect username or password/.test(await page.getByRole("alert").innerText()));
await shot("02-login-error");
problems.console.length = 0; // The rejected login above logs an expected 401.
problems.badResponses.length = 0;
await page.getByLabel("Password").fill(env.ADMIN_PASSWORD);
await page.getByRole("button", { name: "Sign in" }).click();
await page.getByRole("heading", { level: 1, name: "Overview" }).waitFor({ timeout: 15000 });
check("auth", "correct login opens the dashboard", true);
await settle(3000);

// --- Overview, compared with the API ---
const stats = await api("/stats/overview");
const cluster = await api("/cluster/overview");
let body = await text();
check("real data", "Overview: open-incident tile matches the API", new RegExp(`Open incidents ${stats.open_total}\\b`).test(body), `API open_total=${stats.open_total}`);
check("real data", "Overview: healthy count matches the API", body.includes(`${cluster.healthy_pods} / ${cluster.total_pods}`), `${cluster.healthy_pods} / ${cluster.total_pods}`);
check("real data", "Overview: resolved count matches the API", new RegExp(`Resolved, last 7 days ${stats.resolved_7d}\\b`).test(body), `API resolved_7d=${stats.resolved_7d}`);
check("real data", "Overview: every service from the API is listed", cluster.pods.filter((p) => p.service !== "traffic-generator").every((p) => body.includes(p.service)));
check("real data", "Overview: runtime is shown as local", /Runtime: local/.test(body));
const overOverview = await overflow();
check("layout", "Overview: no sideways page scroll at 1280x590", overOverview <= 0, overOverview > 0 ? `${overOverview}px too wide` : "");
await shot("03-overview");
await fullShot("03-overview-full");
const sidebarLinks = await page.locator("aside nav a").count();
const lastLink = page.locator("aside nav a").last();
await lastLink.scrollIntoViewIfNeeded();
check("layout", "sidebar: all 12 links are reachable at this height", sidebarLinks === 12 && (await lastLink.isVisible()), `${sidebarLinks} links`);

// --- Active incidents, empty for real, then live ---
await go("Active incidents", "Active incidents");
const openBefore = await api("/incidents?status=open");
if (openBefore.total === 0) {
  check("states", "Active incidents: real empty state is shown", /No active incidents/.test(await text()));
  await shot("04-active-incidents-empty");
}
const marker = `Browser verification test ${Date.now()}`;
const created = await api("/incidents", { method: "POST", body: JSON.stringify({ service_name: "payment", title: marker, severity: "info" }) });
check("real data", "created a labelled test incident through the API", Boolean(created?.id), created?.id);
let appeared = false;
try {
  await page.getByText(marker).first().waitFor({ timeout: 25000 });
  appeared = true;
} catch { /* reported below */ }
check("real data", "Active incidents: the new incident appears with no reload (live polling)", appeared);
await shot("05-active-incidents-live");
await page.getByPlaceholder("Search title or service").fill("no-incident-matches-this");
await settle();
check("states", "Active incidents: empty search says nothing matched", /No incidents match these filters/.test(await text()));
await page.getByPlaceholder("Search title or service").fill("");
await settle();

// The incident's own page, using a real write from the browser.
await page.getByText(marker).first().click();
await page.getByRole("heading", { level: 1, name: marker }).waitFor();
await settle();
check("real data", "new incident's page opens, with its evidence frozen", /Evidence \(\d+\)/.test(await text()));
await shot("06-test-incident");
await api(`/incidents/${created.id}/resolve`, { method: "POST" });
await settle(7000);
check("real data", "resolving through the API updates the open page with no reload", /Resolved/.test(await text()));

// --- Incident history ---
await go("Incident history", "Incident history");
const history = await api("/incidents?status=resolved&limit=100");
body = await text();
const shownTitles = history.items.slice(0, 5).filter((i) => body.includes(i.title)).length;
check("real data", "History: newest incidents from the API are listed", shownTitles === Math.min(5, history.items.length), `${shownTitles} of ${Math.min(5, history.items.length)}`);
check("real data", "History: the test incident is listed", body.includes(marker));
check("real data", "History: number of rows matches the API", (await page.locator("tbody tr").count()) === history.items.length, `${history.items.length} rows`);
await page.getByLabel("Filter by severity").selectOption("critical");
await settle();
const critical = await api("/incidents?status=resolved&severity=critical&limit=100");
check("real data", "History: severity filter matches the API", (await page.locator("tbody tr").count()) === critical.items.length, `${critical.items.length} critical`);
await page.getByLabel("Filter by severity").selectOption("");
const overHistory = await overflow();
check("layout", "History: no sideways page scroll at 1280x590", overHistory <= 0, overHistory > 0 ? `${overHistory}px too wide` : "");
await shot("07-incident-history");

// --- Root cause analysis on a real experiment ---
const runs = await api("/faults/runs?limit=100");
const run = runs.find((r) => r.batch_id === POST_FIX_BATCH && r.scenario === "database_failure");
const detail = await api(`/incidents/${run.incident_id}`);
await page.goto(`${BASE}/incidents/${run.incident_id}`);
await page.getByRole("heading", { level: 1, name: detail.title }).waitFor({ timeout: 15000 });
await settle(2500);
const finished = detail.diagnoses.filter((d) => d.status === "done");
const firstDiagnosis = await api(`/diagnoses/${finished[0].id}`);
body = await text();
check("real data", "RCA: summary matches the API", body.includes(firstDiagnosis.summary.replace(/\s+/g, " ").slice(0, 60)));
for (const section of ["Confirmed facts", "Inferences", "Hypotheses, ranked"]) check("rca", `RCA: section "${section}" is shown`, body.includes(section));
check("rca", "RCA: ranked hypotheses come from the API, in order", firstDiagnosis.hypotheses.every((h) => body.includes(h.title)), firstDiagnosis.hypotheses.map((h) => h.cause_category).join(", "));
check("rca", "RCA: no confidence percentage is shown", !/\d+\s?%\s*(confiden|probab|likel|sure)/i.test(body));
check("rca", "RCA: every saved analysis can be chosen", finished.length < 2 || (await page.getByLabel("Choose analysis").locator("option").count()) === finished.length, `${finished.length} analyses`);
const overRca = await overflow();
check("layout", "RCA: no sideways page scroll at 1280x590", overRca <= 0, overRca > 0 ? `${overRca}px too wide` : "");
await shot("08-rca");
await fullShot("08-rca-full");

for (const [mode, name] of [["rules", "rules"], ["llm", "llm-only"]]) {
  const choice = finished.find((d) => d.mode === mode);
  if (!choice) { check("rca", `RCA: ${name} analysis exists`, false); continue; }
  const full = await api(`/diagnoses/${choice.id}`);
  await page.getByLabel("Choose analysis").selectOption(choice.id);
  await settle(2000);
  body = await text();
  check("rca", `RCA: choosing the ${name} analysis shows its result`, full.undetermined ? /Undetermined/.test(body) : full.hypotheses.every((h) => body.includes(h.title)), full.hypotheses.map((h) => `${h.cause_category}/${h.support_level}`).join(", "));
  await fullShot(`09-rca-${name}-full`);
}
const expander = page.locator("details summary").first();
if (await expander.count()) { await expander.click(); check("rca", "RCA: an evidence item expands", await page.locator("details[open]").first().isVisible()); }

// Remediation controls: only a dry run, which changes nothing.
const dryRun = page.getByRole("button", { name: /Dry run/ }).first();
if (await dryRun.count()) {
  await dryRun.click();
  await page.getByText("Dry run, nothing changed").first().waitFor({ timeout: 10000 });
  check("rca", "RCA: dry run reports what would happen and changes nothing", true);
  await fullShot("10-rca-dry-run-full");
} else {
  check("rca", "RCA: a dry-run button is offered", false);
}

await page.getByRole("tab", { name: /Evidence/ }).click();
await settle(2000);
const incidentEvidence = await api(`/evidence?incident_id=${run.incident_id}&limit=200`);
check("real data", "RCA evidence tab: item count matches the API", (await page.locator("details").count()) === incidentEvidence.length, `${incidentEvidence.length} items`);
await shot("11-rca-evidence");
await page.getByRole("tab", { name: "Timeline" }).click();
await settle(2000);
const timeline = await api(`/incidents/${run.incident_id}/timeline`);
check("real data", "RCA timeline: entry count matches the API", (await page.locator("ol li").count()) === timeline.length, `${timeline.length} entries`);
await shot("12-rca-timeline");

// --- Evidence explorer ---
await go("Evidence explorer", "Evidence explorer");
await page.getByLabel("Search evidence").fill("database connection failed");
await settle(2500);
const found = await api(`/evidence?limit=100&q=${encodeURIComponent("database connection failed")}`);
check("real data", "Evidence explorer: search matches the API", (await page.locator("details").count()) === found.length && found.length > 0, `${found.length} items`);
await page.getByLabel("Source").selectOption("logs");
await settle(2000);
const fromLogs = await api(`/evidence?limit=100&source=logs&q=${encodeURIComponent("database connection failed")}`);
check("real data", "Evidence explorer: source filter matches the API", (await page.locator("details").count()) === fromLogs.length, `${fromLogs.length} items`);
await shot("13-evidence-explorer");
await page.getByLabel("Search evidence").fill("text-that-no-evidence-contains");
await settle(2000);
check("states", "Evidence explorer: empty result is explained", /No evidence matches/.test(await text()));
await page.getByLabel("Search evidence").fill("");
await page.getByLabel("Source").selectOption("");

// --- Metrics ---
await go("Metrics", "Metrics");
await settle(3000);
const lines = await page.locator("path.recharts-line-curve").count();
check("metrics", "Metrics: chart lines are drawn from real data", lines >= 5, `${lines} lines`);
const live = await api("/metrics/chart?name=request_rate&minutes=15");
check("real data", "Metrics: API has real points for the chart", live.points.length > 5, `${live.points.length} points, query: ${live.query}`);
const firstChart = page.locator(".recharts-wrapper").first();
const box = await firstChart.boundingBox();
await page.mouse.move(box.x + box.width * 0.6, box.y + box.height * 0.5);
await settle(500);
check("metrics", "Metrics: hovering shows a tooltip", await page.locator(".recharts-tooltip-wrapper").first().isVisible());
await shot("14-metrics-hover");
await page.mouse.move(0, 0);
await page.getByRole("button", { name: "Show table" }).first().click();
await settle(500);
check("metrics", "Metrics: each chart has a table view", (await page.locator("table").count()) >= 1);
await page.getByRole("button", { name: "Show chart" }).first().click();
const overMetrics = await overflow();
check("layout", "Metrics: no sideways page scroll at 1280x590", overMetrics <= 0, overMetrics > 0 ? `${overMetrics}px too wide` : "");
await fullShot("14-metrics-full");

// --- Remaining pages: open cleanly and show real data ---
await pageCheck("Cluster health", "Cluster health", "15-cluster");
await pageCheck("Logs", "Logs", "16-logs");
await pageCheck("Traces", "Traces", "17-traces");
const firstTrace = page.locator("tbody button").first();
if (await firstTrace.count()) {
  await firstTrace.click();
  await settle(2000);
  check("real data", "Traces: selecting a trace shows its spans", !/Select a trace/.test(await text()));
  await shot("17-traces-detail");
} else {
  check("real data", "Traces: traces are listed", false);
}
await pageCheck("Knowledge base", "Knowledge base", "18-knowledge");
await page.getByLabel("Search query").fill("container killed exit code 137 memory limit");
await page.getByRole("button", { name: "Search", exact: true }).click();
await page.getByText("OOMKilled and memory exhaustion").first().waitFor({ timeout: 30000 });
check("real data", "Knowledge base: real semantic search returns the right guide", true);
await pageCheck("Fault lab", "Fault lab", "19-fault-lab");
await pageCheck("Evaluation", "Evaluation", "20-evaluation");
const evaluationModes = (await api("/evaluation/summary")).modes.length;
const labelled = await page.locator(".recharts-yAxis .recharts-cartesian-axis-tick").count();
check("layout", "Evaluation: every mode in the accuracy chart has a label", labelled === evaluationModes, `${labelled} labels, ${evaluationModes} modes`);
const clipped = await page.evaluate(() => [...document.querySelectorAll("section")].filter((s) => /Details by mode/.test(s.querySelector("h2")?.textContent ?? "")).map((s) => s.querySelector(".overflow-x-auto")).filter((t) => t && t.scrollWidth > t.clientWidth).length);
check("layout", "Evaluation: the details table fits without hidden columns at 1280x590", clipped === 0);
const statusStarted = performance.now();
await api("/system/status");
const statusSeconds = (performance.now() - statusStarted) / 1000;
check("network", "status API answers in under 1.5 s with Ollama stopped", statusSeconds < 1.5, `${statusSeconds.toFixed(2)} s`);
const navFits = await page.evaluate(() => { const nav = document.querySelector("nav"); return nav.scrollHeight <= nav.clientHeight; });
check("layout", "sidebar: all links are visible without scrolling at 1280x590", navFits);
await pageCheck("Settings", "Settings", "21-settings");
check("real data", "Settings: audit log shows the verification's own actions", (await text()).includes("Incident: created") || (await text()).includes("Incident: resolved"));

// Everything above should have been clean.
const clean = JSON.parse(JSON.stringify(problems));
check("console", "no console errors or warnings in normal use", clean.console.length === 0, clean.console.slice(0, 3).join(" | "));
check("console", "no uncaught page errors", clean.pageErrors.length === 0, clean.pageErrors.slice(0, 3).join(" | "));
check("network", "no failed requests", clean.failedRequests.length === 0, clean.failedRequests.slice(0, 3).join(" | "));
check("network", "no 4xx or 5xx responses", clean.badResponses.length === 0, clean.badResponses.slice(0, 3).join(" | "));
collecting = false;

// --- Loading, error and empty states, forced by intercepting API calls in this browser only ---
await page.route("**/api/v1/incidents?*", async (route) => { await new Promise((r) => setTimeout(r, 2500)); await route.continue(); });
await page.goto(`${BASE}/history`);
await page.getByText("Loading…").first().waitFor({ timeout: 8000 });
check("states", "loading state is shown while data is on its way", true);
await shot("22-state-loading");
await page.unroute("**/api/v1/incidents?*");

const failing = (status, message) => (route) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify({ data: null, error: { code: "x", message } }) });
const FALSE_CLAIM = /No open incidents|No resolved incidents|No active incidents|No log lines|No evidence matches|No traces in|No documents yet|No experiments yet|Loading…/;

// The overview must never report "no open incidents" when it couldn't check.
await page.route("**/api/v1/incidents?*", failing(503, "database: connection refused"));
await page.route("**/api/v1/system/status", failing(503, "status: connection refused"));
await page.goto(`${BASE}/`);
await page.getByRole("heading", { level: 1, name: "Overview" }).waitFor();
await page.getByText("Could not load this: database: connection refused").waitFor({ timeout: 8000 }).catch(() => {});
await settle(1000);
const overviewClaim = (await text()).match(FALSE_CLAIM)?.[0];
check("states", "Overview: during a failure, it doesn't report no open incidents or keep loading", !overviewClaim, overviewClaim ?? "");
check("states", "Overview: says the components and runtime are unavailable", (await text()).includes("status: connection refused") && (await text()).includes("Runtime: unavailable"));
await shot("23-state-error-overview");
await page.unroute("**/api/v1/incidents?*");
await page.unroute("**/api/v1/system/status");

for (const [path, heading, name, pattern] of [
  ["/history", "Incident history", "history", "**/api/v1/incidents?*"],
  ["/evidence", "Evidence explorer", "evidence", "**/api/v1/evidence?*"],
  ["/cluster", "Cluster health", "cluster", "**/api/v1/cluster/**"],
  ["/logs", "Logs", "logs", "**/api/v1/logs/**"],
  ["/traces", "Traces", "traces", "**/api/v1/traces?*"],
  ["/evaluation", "Evaluation", "evaluation", "**/api/v1/evaluation/**"],
  ["/knowledge", "Knowledge base", "knowledge", "**/api/v1/knowledge/documents"],
  ["/fault-lab", "Fault lab", "fault-lab", "**/api/v1/faults/**"],
  ["/settings", "Settings", "settings", "**/api/v1/settings/thresholds"],
]) {
  await page.route(pattern, failing(503, "prometheus: connection refused"));
  await page.goto(`${BASE}${path}`);
  await page.getByRole("heading", { level: 1, name: heading }).waitFor();
  try {
    await page.getByRole("alert").first().waitFor({ timeout: 8000 });
    check("states", `${heading}: API failure shows the error, and the page survives`, /connection refused/.test(await page.getByRole("alert").first().innerText()));
    // Other cards may still be waiting on their own requests. A stuck spinner stays and fails below.
    await page.getByText("Loading…").first().waitFor({ state: "hidden", timeout: 6000 }).catch(() => {});
    const claim = (await text()).match(FALSE_CLAIM)?.[0];
    check("states", `${heading}: during a failure, it doesn't say the list is empty or keep loading`, !claim, claim ?? "");
  } catch {
    check("states", `${heading}: API failure shows the error`, false, "no alert shown");
  }
  await shot(`23-state-error-${name}`);
  await page.unroute(pattern);
}
await page.route("**/api/v1/metrics/chart*", failing(503, "prometheus: connection refused"));
await page.goto(`${BASE}/metrics`);
await page.getByRole("heading", { level: 1, name: "Metrics" }).waitFor();
await page.getByText("connection refused").first().waitFor({ timeout: 8000 }).catch(() => {});
check("states", "Metrics: Prometheus failure is shown on every chart", (await page.getByText("connection refused").count()) === 5, `${await page.getByText("connection refused").count()} of 5`);
await shot("23-state-error-metrics");
await page.unroute("**/api/v1/metrics/chart*");

await page.route("**/api/v1/**", (route) => route.abort());
await page.goto(`${BASE}/history`);
await page.getByRole("heading", { level: 1, name: "Incident history" }).waitFor();
await page.getByRole("alert").first().waitFor({ timeout: 8000 }).catch(() => {});
const downMessage = await page.getByRole("alert").first().innerText().catch(() => "none");
check("states", "backend completely unreachable: a plain-language error shows, not a blank page", /Cannot reach the backend/.test(downMessage), downMessage);
const downClaim = (await text()).match(FALSE_CLAIM)?.[0];
check("states", "backend completely unreachable: it doesn't say the list is empty", !downClaim, downClaim ?? "");
await shot("24-state-backend-down");
await page.unroute("**/api/v1/**");

const empty = (data) => (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ data, error: null }) });
await page.route("**/api/v1/incidents?*", empty({ total: 0, items: [] }));
await page.goto(`${BASE}/history`);
await page.getByText("No resolved incidents yet").waitFor({ timeout: 8000 });
check("states", "History: empty state", true);
await shot("25-state-empty-history");
await page.unroute("**/api/v1/incidents?*");
await page.route("**/api/v1/metrics/chart*", empty({ name: "x", query: "x", points: [] }));
await page.goto(`${BASE}/metrics`);
await page.getByText("No data in this period").first().waitFor({ timeout: 8000 });
check("states", "Metrics: empty state", (await page.getByText("No data in this period").count()) === 5);
await page.unroute("**/api/v1/metrics/chart*");
await page.route("**/api/v1/evaluation/**", (route) => route.request().url().includes("summary") ? empty({ runtimes: [], fault_runs: 0, detected: 0, missed: 0, invalid_or_failed: 0, mean_detection_delay_seconds: null, median_detection_delay_seconds: null, control_runs: 0, false_positives: 0, false_positive_rate: null, controls: {}, modes: [], per_scenario: [] })(route) : empty([])(route));
await page.goto(`${BASE}/evaluation`);
await page.getByText("No experiments yet").first().waitFor({ timeout: 8000 });
check("states", "Evaluation: empty state invents no numbers", !/\d+%/.test(await text()));
await shot("26-state-empty-evaluation");
await page.unroute("**/api/v1/evaluation/**");

await page.route("**/api/v1/incidents?*", failing(401, "Invalid or expired token"));
await page.goto(`${BASE}/history`);
await page.getByRole("button", { name: "Sign in" }).waitFor({ timeout: 10000 });
check("states", "expired session returns to the login page", page.url().endsWith("/login"), page.url());
await page.unroute("**/api/v1/incidents?*");

// --- Other screen sizes, including dark theme ---
async function atSize(name, width, height, scale, colorScheme) {
  const context = await browser.browser()?.newContext?.({ viewport: { width, height }, deviceScaleFactor: scale, colorScheme });
  const other = context ? await context.newPage() : await browser.newPage();
  if (!context) { await other.setViewportSize({ width, height }); await other.emulateMedia({ colorScheme }); }
  await other.goto(`${BASE}/login`);
  await other.evaluate(() => sessionStorage.clear());
  await other.goto(`${BASE}/login`);
  await other.getByLabel("Username").fill(env.ADMIN_USERNAME || "admin");
  await other.getByLabel("Password").fill(env.ADMIN_PASSWORD);
  await other.getByRole("button", { name: "Sign in" }).click();
  await other.getByRole("heading", { level: 1, name: "Overview" }).waitFor({ timeout: 15000 });
  await other.waitForTimeout(2500);
  const failures = [];
  for (const [path, label] of [["/", "overview"], ["/history", "history"], [`/incidents/${run.incident_id}`, "rca"], ["/metrics", "metrics"], ["/evaluation", "evaluation"]]) {
    await other.goto(`${BASE}${path}`);
    await other.waitForTimeout(2500);
    const over = await overflow(other);
    if (over > 0) failures.push(`${label} +${over}px`);
    await fullShot(`30-${name}-${label}`, other);
  }
  check("layout", `${name} (${width}x${height}): no sideways page scroll`, failures.length === 0, failures.join(", "));
  if (name === "phone") {
    await other.getByRole("button", { name: "Open menu" }).click();
    await other.getByRole("link", { name: "Incident history" }).click();
    await other.getByRole("heading", { level: 1, name: "Incident history" }).waitFor({ timeout: 10000 });
    check("layout", "phone: the menu opens and navigates", true);
  }
  await other.close();
  await context?.close();
}
await atSize("full-hd", 1920, 1080, 1, "light");
await atSize("dark-laptop", 1280, 590, 1.5, "dark");
await atSize("phone", 390, 844, 2, "light");

// Not pass or fail: no fault is injected here, so any other incident in this window was raised by real conditions.
const recent = (await api("/incidents?limit=30")).items;
const unplanned = recent.filter((i) => new Date(i.detected_at).getTime() >= startedAt && !i.title.startsWith("Browser verification")).map((i) => ({ title: i.title, severity: i.severity, detected_at: i.detected_at, resolved_at: i.resolved_at, id: i.id }));
console.log(`\nNOTE incidents raised during this run with no fault injected: ${unplanned.length}`);
unplanned.forEach((i) => console.log(`NOTE ${i.detected_at} ${i.severity} ${i.title}`));

writeFileSync(join(OUT, "results.json"), JSON.stringify({ at: new Date().toISOString(), browser: "Google Chrome, headless, driven by playwright-core", checks: results, problemsInNormalUse: clean, unplannedIncidents: unplanned }, null, 2));
const failed = results.filter((r) => !r.pass);
console.log(`\n${results.length - failed.length} of ${results.length} checks passed`);
await browser.close();
rmSync(profile, { recursive: true, force: true });
process.exitCode = failed.length ? 1 : 0;
