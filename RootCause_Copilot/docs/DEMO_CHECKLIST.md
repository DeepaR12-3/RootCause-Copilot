# Final demonstration checklist

Rehearsed three times on 2026-11-01 through the dashboard in headless Chrome. The last run passed all 10 steps in 4 min 27 s. Evidence is in `reports/finalization/`. All timings below were measured on this laptop and will vary.

## Before the day

- [ ] Run through this checklist once yourself in your normal, visible Chrome window. Rehearsals were headless, so nobody has watched the screen live.
- [ ] Keep the screenshots in `reports/finalization/` easy to reach, as a fallback.
- [ ] Have your login ready. The username and password are in `.env`. Don't show that file on screen.

## 15 minutes before

Don't run tests, builds or large downloads in this period. Heavy work on this laptop opened a warning incident during rehearsal.

- [ ] Plug in the charger. Close VS Code, extra browser tabs and other large apps.
- [ ] In PowerShell, in the project folder, run:
  ```powershell
  .\scripts\mode.ps1 investigate
  .\scripts\mode.ps1 status
  ```
- [ ] Confirm supervisor, Prometheus, backend and Ollama all show `running`. Aim for at least 1.5 GB of free RAM.
- [ ] Open <http://127.0.0.1:8000> and sign in.

## Just before you start

On the Overview page:

- [ ] **Open incidents is 0.** If not, wait. The experiment won't start until everything is healthy, and incidents usually clear within about 4 minutes.
- [ ] Healthy components is 5 / 5.
- [ ] Database, Runtime, Prometheus and Traces are Up. Local LLM is Idle. Detection is Running.

## The demonstration, about 5 minutes

| # | Do this | You should see | Rehearsed time | Say this |
|---|---|---|---|---|
| 1 | **Overview** | Live health, with nothing open | | "A small shop application, monitored locally. These are real processes, managed by a supervisor that imitates Kubernetes." |
| 2 | **Fault lab**: tick *Database connection failure*, then **Start experiments** | Progress banner | Starts within seconds if healthy; up to about 2 min if an experiment just ran | "I'm stopping the real database." |
| 3 | **Active incidents**, and wait | *Service unavailable on shop-db*, critical, with no reload | 10 to 22 s after injection | "It was detected from runtime state and metrics." |
| 4 | Open the incident | Analysis appears once evidence is frozen | About 35 s more | "Evidence is frozen when collected, and the database refuses edits to it." |
| 5 | Read **Root Cause Analysis** | *The shop database is unavailable*, strong evidence, ranked first | The rules took under 0.1 s | "Facts, inferences and hypotheses are kept separate. There are no invented confidence percentages." |
| 6 | Open the **Evidence** and **Timeline** tabs | Frozen items and the sequence of events | | |
| 7 | Under *Inspect DB connectivity*: **Dry run**, **Approve**, **Execute…**, **Yes, execute** | Status `executed`, result `reachable: true` | Seconds | "AI can't run commands. Actions come from a fixed list and a person must approve them." **See the note below.** |
| 8 | **Run AI analysis**, and wait | A notice while it runs. Then choose *Combined* from the **Analysis** menu | 1 to 2 min | "The rules choose the ranking. The local model only adds an explanation, and it's labelled as the model's reading." |
| 9 | **Metrics** | Failure spike, then recovery | | "These are live values from Prometheus." |
| 10 | **Evaluation** | The new run is counted | | "These numbers are calculated from stored experiments, and the page states their limits." |
| 11 | **Overview**, if time allows | Incident resolved, 0 open | Open for 3 to 4 min in total | |

**Note for step 7:** `reachable: true` looks odd during a database incident. The Fault lab restarts the database as soon as evidence is frozen, so by this step it really is back up. Say so before anyone asks.

**Leave alone during the demonstration:** *Restart deployment* has never been run on a real service. Other analyses and actions, such as the second hypothesis, aren't needed.

## If something goes wrong

| What happens | What to do |
|---|---|
| A warning incident is already open | Wait for it to clear, and explain that the laptop was busy |
| The experiment seems stuck on "waiting for a healthy baseline" | Something is still open, or the 2-minute gap between experiments is running. Wait |
| AI analysis is slow, or says the model failed | The result falls back to the rules and says so. Explain that this is by design, and move on. `llama3.2:1b` failed on 2 of 10 incidents in the evaluation |
| The model's explanation is weak or wrong | Point out that it's labelled and that it doesn't choose the top cause. Don't defend it |
| A page shows "Could not load this" | Run `.\scripts\mode.ps1 status`, then refresh the page |
| Anything else fails | Use the screenshots in `reports/finalization/`, and say they're from the rehearsal |

## Honest answers to likely questions

**Say:**
- It detected all 24 injected faults, on the local runtime with this project's own fault scenarios.
- Rules were right on these faults, but the same author wrote the rules and the faults. That makes the 100% optimistic for failures it hasn't seen.
- The local model alone found the right cause first in only 3 of 10 cases with `llama3.2:1b` and 1 of 10 with `qwen2.5:1.5b`. That measurement is why the rules rank and the model only explains.
- The 0.1 errors/s database alarm level comes from just 4 incidents. It trades away alarms on very small failure rates.

**Don't claim:**
- That it has run on Kubernetes or Docker. That code is written and the manifests pass schema validation, but it has never run.
- That the AI cites documents, or that a guide proves the diagnosis. "Related Guide Section" is the retrieved section most similar to the top cause, chosen without the model, and is for further reading only. See `reports/evaluations/citation_experiment.md`.
- That false alarms are solved. A warning opened under load in rehearsal, and "0 / 6" counts planned no-fault runs only.
- That remediation restarts are proven. Only the read-only check has run on a real service.

## Afterwards

- [ ] `.\scripts\mode.ps1 monitor` stops the model and keeps monitoring running. `.\scripts\mode.ps1 stop` stops everything.
- Each demonstration adds one more real run to the evaluation totals. That's expected.
- Don't run `scripts\verify_dashboard.mjs` shortly before a demonstration. It adds a labelled test incident to the history.
