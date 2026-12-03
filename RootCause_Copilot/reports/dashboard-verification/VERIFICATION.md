# Dashboard browser verification

Date: 2026-11-01. Script: `scripts/verify_dashboard.mjs`. Raw results: `results.json` and `verify.log` in this folder.

## Result

**93 of 93 checks passed on the final run.** No console errors or warnings, uncaught page errors, failed requests or 4xx/5xx responses in normal use.

| Run | Result | What it found |
|---|---|---|
| 1, before fixes | 68 of 70 | Router warning and phone overflow. Viewing the screenshots found more that the checks had passed (below). Saved in `run-1-before-fixes/` |
| 2, after fixes, with stricter checks | 92 of 93 | The 1 failure was the check itself: it looked after 0.5 s while another card's request was still running. Saved in `run-2/` |
| 3, final | 93 of 93 | |

The later runs have more checks because the first version was too weak. Their totals aren't comparable with run 1.

## How it was tested

- **Browser:** the installed Google Chrome, headless, driven by Playwright, with a temporary profile. Nobody watched a visible window.
- **Data:** the real backend on port 8000, real PostgreSQL, Prometheus and sample services. On-screen values were compared with values read separately from the API.
- **Laptop size:** 1280x590 CSS pixels at scale 1.5. That is an estimate of a maximized window on this 1920x1080 screen at 150% scaling. Also checked: 1920x1080, dark theme, and a 390x844 phone.
- **Live updates:** a labelled test incident was created through the API and appeared without a reload. Resolving it updated the open page. This ran once per run, so three `Browser verification test ...` incidents remain in the history, and they count towards the resolved totals.
- **Loading, error and empty states:** forced by intercepting API calls in that browser only. **No real outage was caused**, so these show how the page reacts to a failed response, not that a real failure produces that exact response.

## Problems found and fixed

| Problem | Found by | Fix |
|---|---|---|
| During an API failure, pages said "No resolved incidents yet" under the error. The Overview's "No open incidents" was the same risk: false reassurance | Viewing screenshots; the check had passed | New "Could not load this" state on every page with a list |
| Cluster, Evaluation and others showed "Loading…" forever after a failure | Viewing screenshots | Same fix |
| Failed requests for Overview incidents, system status, Fault lab and Settings showed no error | Reading the code after the above | Errors are now shown |
| "Failed to fetch" when the backend was down | Viewing screenshots | "Cannot reach the backend. Check that it is running." |
| "Citations that do not exist: E1...E13", next to those same 13 items accepted as evidence | Viewing screenshots | Reworded. See "Correction" below |
| Status API took about 2.8 s while Ollama was stopped, leaving "Loading…" and "Runtime: …" on screen | Viewing screenshots, then timing it | Windows spends about 2 s retrying a refused connection, so a 0.5 s connect limit now applies. Now 0.95 s in the browser run |
| Evaluation chart hid most of its labels, so bars couldn't be identified | Viewing screenshots | Horizontal chart with a label on every row |
| Evaluation details table hid columns at laptop size | Viewing screenshots | Full-width layout |
| Page wider than a phone screen (Overview +143 px, Evaluation +282 px) | Check | Grids are limited to the screen width; wide tables scroll inside their card |
| React Router warning in the console | Check | Future flags turned on |
| "Llm", "Cpu", "Db", "Http" | Viewing screenshots | Acronyms are capitalised |
| A rules row with no version looked identical to the current rules | Viewing screenshots | Labelled "earlier version" |
| Settings link cut off at laptop height | Viewing screenshots | Tighter sidebar; all links now fit |
| "False alarms 0 / 6" could be read as "never any false alarms" | Unplanned incidents below | The tile now says planned runs only |

### Correction to reported numbers

I reported 92 rejected citations for `qwen2.5:1.5b` in LLM-only mode and described them as the model pasting text. The saved data shows **79 were not IDs and 13 were real evidence IDs**. Those 13 came from one incident, where the validator's logic means they can only have been rejected in the `documents` field. The count of 92 stands, but "do not exist" was wrong for those 13. No accuracy figure changes.

## Finding that wasn't fixed: alarms during the first run

Two **critical** incidents, "Database connection failures on inventory", opened during run 1 at 19:02:01 and 19:05:11, with no fault injected. Runs 2 and 3 had none.

- **The symptom was real:** inventory logged `database connection failed: connection timeout expired`, and storefront's request timed out.
- **It was small:** the second incident's signal shows a rate of about 2%, with one signal counted.
- **Likely cause, not proven:** the load from the browser test itself. The backend's last poll recorded host CPU at 98%, and free memory was about 1 GB.
- **Diagnosis:** rules-v2 ranked `host_resource_pressure` first and `db_unavailable` second, both rated moderate. That is plausible and encouraging for a case the rules weren't tuned on, but there's no ground truth to score it against.
- **Why it matters:** any failed database connection opens a critical incident at once. `db_connection_failure` isn't one of the signals that must persist. A loaded laptop can therefore raise a critical alarm during a demo.
- **Why it wasn't changed:** it would alter detection, so the fault experiments would need repeating.

## Not tested

- Actions that change the system from the dashboard: approving or executing remediation, starting a fault experiment, uploading or deleting a document, saving thresholds. Remediation was dry run only.
- The "Run AI analysis" button, because Ollama was stopped. Saved AI results were displayed.
- Other browsers, including Edge, and visible (non-headless) Chrome.
- The dashboard against Kubernetes. Everything here is on the local runtime.
- Screen readers. Accessibility was not audited.

## Small issues left as they are

- Opening a resolved incident highlights "Active incidents" in the sidebar.
- The advice "it has already restarted" appeared on `shop-db` when evidence showed it stopped with 0 restarts. It's fixed text for that cause, shown here on a wrong model-only hypothesis.
- The "By scenario" table has one Rules column, combining rule versions.
- On a phone, wide tables must be scrolled sideways inside their card.

## Other test results after the fixes

| Suite | Result |
|---|---|
| Frontend tests, mocked API | 15 passed (was 10), `reports/tests/frontend.txt` |
| TypeScript and production build | Pass |
| Full backend suite | 192 passed, `reports/tests/backend.xml` |
| Ruff | Clean |

## Screenshots

| Files | Shows |
|---|---|
| `01`, `02` | Login and wrong password |
| `03` to `07` | Overview, active incidents, test incident, history |
| `08` to `12` | RCA: each analysis mode, dry run, evidence, timeline |
| `13`, `14` | Evidence explorer, metrics with tooltip |
| `15` to `21` | Cluster, logs, traces, knowledge, fault lab, evaluation, settings |
| `22` to `26` | Forced loading, error and empty states |
| `30-*` | Full HD, dark laptop and phone |
| `run-1-before-fixes/` | The original problems, for comparison |
