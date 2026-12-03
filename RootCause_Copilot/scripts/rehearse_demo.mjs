// One full demonstration, driven through the dashboard in headless Chrome, on the local runtime:
// inject a database failure, watch it get detected, read the root cause, run a read-only remediation
// through approval, ask the local model to explain, and see the system recover.
//   .\scripts\mode.ps1 investigate
//   node scripts/rehearse_demo.mjs
// This is a real experiment: it stops the shop database for a short time and adds one fault run to the evaluation.
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";

const ROOT = resolve(import.meta.dirname, "..");
const require = createRequire(join(ROOT, ".local/tools/pw/"));
const { chromium } = require("playwright-core");

const BASE = "http://127.0.0.1:8000";
const OUT = join(ROOT, "reports/finalization");
mkdirSync(OUT, { recursive: true });
const env = Object.fromEntries(readFileSync(join(ROOT, ".env"), "utf8").split(/\r?\n/).filter((l) => /^[A-Z_]+=/.test(l)).map((l) => [l.slice(0, l.indexOf("=")), l.slice(l.indexOf("=") + 1)]));

const started = Date.now();
const steps = [];
const problems = [];
const seconds = () => ((Date.now() - started) / 1000).toFixed(1);
function step(name, pass, detail = "") {
  steps.push({ at_seconds: Number(seconds()), name, pass: Boolean(pass), detail: String(detail).slice(0, 600) });
  console.log(`${pass ? "PASS" : "FAIL"} [${seconds()} s] ${name}${detail ? ` :: ${String(detail).slice(0, 220)}` : ""}`);
}

const form = new URLSearchParams({ username: env.ADMIN_USERNAME || "admin", password: env.ADMIN_PASSWORD });
const token = (await (await fetch(`${BASE}/api/v1/auth/login`, { method: "POST", body: form })).json()).access_token;
const apiRetries = [];
async function api(path) {
  for (let attempt = 1; ; attempt += 1) {
    try {
      return (await (await fetch(`${BASE}/api/v1${path}`, { headers: { Authorization: `Bearer ${token}` } })).json()).data;
    } catch (error) {
      apiRetries.push({ at_seconds: Number(seconds()), path, cause: error.cause?.code ?? error.cause?.message ?? error.message });
      if (attempt === 3) throw error;
      await new Promise((r) => setTimeout(r, 2000));
    }
  }
}
async function until(condition, timeoutMs, label) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const value = await condition();
    if (value) return value;
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new Error(`Timed out waiting for ${label}`);
}

const profile = mkdtempSync(join(ROOT, ".local/temp/chrome-demo-"));
const browser = await chromium.launchPersistentContext(profile, { channel: "chrome", headless: true, viewport: { width: 1280, height: 590 }, deviceScaleFactor: 1.5, colorScheme: "light" });
const page = browser.pages()[0] ?? (await browser.newPage());
page.on("console", (m) => { if (["error", "warning"].includes(m.type())) problems.push(`${m.type()}: ${m.text()}`.slice(0, 300)); });
page.on("pageerror", (e) => problems.push(String(e).slice(0, 300)));
page.on("response", (r) => { if (r.status() >= 400) problems.push(`${r.status()} ${r.url()}`); });
page.on("requestfailed", (r) => { if (r.failure()?.errorText !== "net::ERR_ABORTED") problems.push(`failed ${r.url()} ${r.failure()?.errorText}`); });
const shot = (name, fullPage = false) => page.screenshot({ path: join(OUT, `demo-${name}.png`), fullPage });

let exitCode = 0;
const summary = {};
try {
  // 1. Healthy starting point
  await page.goto(`${BASE}/login`);
  await page.getByLabel("Username").fill(env.ADMIN_USERNAME || "admin");
  await page.getByLabel("Password").fill(env.ADMIN_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("heading", { level: 1, name: "Overview" }).waitFor({ timeout: 20000 });
  await page.getByText("Local LLM").waitFor({ timeout: 20000 });
  // The first item on the checklist: don't start until nothing is open.
  const baseline = await until(async () => { const s = await api("/stats/overview"); return s.open_total === 0 ? s : null; }, 300000, "no open incidents");
  const cluster = await api("/cluster/overview");
  await page.waitForTimeout(12000);
  step("1. Overview starts healthy", baseline.open_total === 0 && cluster.healthy_pods === cluster.total_pods, `${baseline.open_total} open, ${cluster.healthy_pods}/${cluster.total_pods} healthy`);
  await shot("1-healthy");

  // 2. Inject the fault from the Fault lab
  const before = new Set((await api("/incidents?limit=100")).items.map((i) => i.id));
  await page.getByRole("link", { name: "Fault lab" }).click();
  await page.getByRole("checkbox", { name: /Database connection failure/ }).check();
  await shot("2-fault-lab");
  await page.getByRole("button", { name: "Start experiments" }).click();
  const injected = await until(async () => { const s = await api("/faults/status"); return s.running && s.phase === "waiting for detection" ? s : null; }, 330000, "the fault to be injected");
  const injectedAt = Date.now();
  step("2. Fault lab stopped the shop database", true, `batch ${injected.batch_id}`);

  // 3. Detection appears on screen without a reload
  await page.getByRole("link", { name: /Active incidents/ }).click();
  const link = page.getByRole("link", { name: /on (shop-db|inventory)/ }).first();
  await link.waitFor({ timeout: 150000 });
  const onScreen = (Date.now() - injectedAt) / 1000;
  const incident = await until(async () => (await api("/incidents?limit=100")).items.find((i) => !before.has(i.id)), 30000, "the new incident in the API");
  summary.incident_id = incident.id;
  summary.detection_on_screen_seconds = Number(onScreen.toFixed(1));
  step("3. Incident appeared on screen with no reload", incident.severity === "critical", `${incident.title}, ${incident.severity}, ${onScreen.toFixed(1)} s after injection`);
  await shot("3-incident");
  await link.click();

  // 4. Evidence is frozen and the rule engine names the cause
  const rules = await until(async () => {
    const detail = await api(`/incidents/${incident.id}`);
    return detail.diagnoses?.find((d) => d.mode === "rules" && d.status === "done");
  }, 150000, "the rule analysis");
  const diagnosis = await api(`/diagnoses/${rules.id}`);
  const top = diagnosis.hypotheses[0];
  summary.rules_top_cause = top?.cause_category;
  summary.rules_support = top?.support_level;
  step("4. Rules name the injected cause first", top?.cause_category === "db_unavailable", `${top?.cause_category}, ${top?.support_level} evidence, ${diagnosis.duration_ms} ms`);
  await page.getByText("Confirmed facts").waitFor({ timeout: 20000 });
  await shot("4-rca", true);
  await page.getByRole("tab", { name: /Evidence/ }).click();
  await page.waitForTimeout(1200);
  await shot("5-evidence");
  await page.getByRole("tab", { name: "Timeline" }).click();
  await page.waitForTimeout(1200);
  await shot("6-timeline");
  await page.getByRole("tab", { name: /Root cause analysis/i }).click();

  // 5. A read-only remediation goes through dry run, approval and confirmation
  const row = page.locator("li").filter({ hasText: "Inspect DB connectivity" }).last();
  await row.waitFor({ timeout: 15000 });
  await row.getByRole("button", { name: "Dry run" }).click();
  await row.getByText("Dry run, nothing changed").waitFor({ timeout: 20000 });
  await row.getByRole("button", { name: "Approve" }).click();
  await row.getByRole("button", { name: /Execute/ }).click();
  await row.getByRole("button", { name: "Yes, execute" }).click();
  await row.locator("pre").waitFor({ timeout: 30000 });
  const outcome = (await row.locator("pre").innerText()).replace(/\s+/g, " ");
  summary.remediation_result = outcome;
  step("5. Read-only database check ran after approval", /executed/.test((await row.innerText()).toLowerCase()), outcome);
  await row.scrollIntoViewIfNeeded();
  await shot("7-remediation");

  // 6. The local model explains, on the same frozen evidence
  const analysisStarted = Date.now();
  await page.getByRole("button", { name: "Run AI analysis" }).click();
  const combined = await until(async () => {
    const detail = await api(`/incidents/${incident.id}`);
    return detail.diagnoses?.find((d) => d.mode === "combined" && ["done", "failed"].includes(d.status));
  }, 420000, "the AI analysis");
  const ai = await api(`/diagnoses/${combined.id}`);
  summary.ai_seconds = Number(((Date.now() - analysisStarted) / 1000).toFixed(1));
  summary.ai_status = combined.status;
  summary.ai_llm_status = ai.llm_status;
  summary.ai_model = ai.model_name;
  summary.ai_top_cause = ai.hypotheses?.[0]?.cause_category;
  summary.ai_explanation = ai.hypotheses?.[0]?.explanation;
  summary.ai_llm_error = ai.validator_report?.llm_error ?? null;
  step("6. AI analysis finished; rules keep the top cause", combined.status === "done" && summary.ai_top_cause === "db_unavailable", `model status: ${ai.llm_status}, ${ai.model_name}, ${summary.ai_seconds} s`);
  await page.getByLabel("Choose analysis").selectOption(combined.id).catch(() => {});
  await page.waitForTimeout(1500);
  await shot("8-ai-analysis", true);

  // 7. Recovery is detected
  const resolved = await until(async () => { const d = await api(`/incidents/${incident.id}`); return d.status === "resolved" ? d : null; }, 300000, "the incident to resolve");
  const after = await api("/cluster/overview");
  summary.incident_duration_seconds = (new Date(resolved.resolved_at) - new Date(resolved.detected_at)) / 1000;
  step("7. System recovered and the incident resolved itself", after.healthy_pods === after.total_pods, `open for ${summary.incident_duration_seconds.toFixed(0)} s, ${after.healthy_pods}/${after.total_pods} healthy`);

  // 8. The supporting pages show it
  await page.getByRole("link", { name: "Metrics" }).click();
  await page.getByRole("heading", { level: 1, name: "Metrics" }).waitFor();
  await page.waitForTimeout(3000);
  await shot("9-metrics");
  await page.getByRole("link", { name: "Evaluation" }).click();
  await page.getByRole("heading", { level: 1, name: "Evaluation" }).waitFor();
  await page.waitForTimeout(3000);
  await shot("10-evaluation");
  const runs = await api("/faults/runs?limit=5");
  const run = runs.find((r) => r.incident_id === incident.id);
  summary.fault_run_status = run?.status;
  summary.detection_delay_seconds = run?.detection_delay_s;
  step("8. Fault run recorded as detected", run?.status === "detected", `delay ${run?.detection_delay_s} s`);

  const others = (await api("/incidents?limit=100")).items.filter((i) => !before.has(i.id) && i.id !== incident.id);
  summary.other_incidents = others.map((i) => `${i.severity}: ${i.title}`);
  step("9. No other incident opened during the demonstration", others.length === 0, summary.other_incidents.join("; "));
  step("10. No console errors or failed requests", problems.length === 0, problems.slice(0, 3).join(" | "));
} catch (error) {
  step("Rehearsal stopped early", false, error.message);
  await shot("failure", true).catch(() => {});
}

exitCode = steps.every((s) => s.pass) ? 0 : 1;
writeFileSync(join(OUT, "rehearsal.json"), JSON.stringify({ at: new Date().toISOString(), browser: "Google Chrome, headless", runtime: "local", total_seconds: Number(seconds()), summary, steps, problems, apiRetries }, null, 2));
console.log(`\n${steps.filter((s) => s.pass).length} of ${steps.length} steps passed in ${seconds()} s`);
await browser.close();
rmSync(profile, { recursive: true, force: true });
process.exitCode = exitCode;
