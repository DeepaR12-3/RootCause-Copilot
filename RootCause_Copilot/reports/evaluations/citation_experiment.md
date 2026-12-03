# Citation relevance: one bounded attempt

Run 2026-11-02 on `llama3.2:1b`, entirely in a throwaway copy of the database. The demonstration database was stopped during the model runs and gained no rows. Raw model output and the scripts are in `citation-experiment/`.

## Result

The attempt met the targets set before it ran, but **the model still does not choose citations by reading them.**

| Target, set before any held-out run | Needed | Implemented pipeline, batch `05dca1f7` | Met? |
|---|---|---|---|
| Relevance of citations kept | at least 70% | 14/17 (82%) | Yes |
| Right guide cited, where it was retrieved | at least 70% | 8/9 (89%) | Yes |

Reversing the order of the sections on the same incidents dropped relevance from 84% to 56%, and the model still chose D1 and D2. Most of the improvement comes from retrieval order and from stopping the model attaching guides to causes it invented.

## Why the model picks D1 and D2

| Test | Result |
|---|---|
| Current prompt, sections reversed (batch `cc1e01d4`) | Cited D1 and D2 in 10 of 10 incidents, whatever those positions held |
| One cause, up to 3 citations allowed (`cc1e01d4`) | Cited exactly D1 and D2 in 9 of 9 answers, so the former limit of 2 is not the reason |
| One cause, sections reversed (`05dca1f7`) | Cited D1 and D2 in 10 of 10 |
| Evidence citations, all 6 experiment runs | Start E1, E2, E3 in 57 of 59 answers |

The model lists IDs in order, with the same habit for evidence and documents. It does not appear to weigh their content.

## Measures, kept separate

"Relevance" means the cited section's guide is the hand-labelled guide for the cause it was cited for. The first three rows are experiment runs of the prompts; the "implemented" rows are the real pipeline.

| Version | Batch | Citation validity | Relevance | Right guide cited, where retrieved | Model failures |
|---|---|---|---|---|---|
| Previous (`v3`), as stored | `cc1e01d4` | 30/30 | 9/30 (30%) | not comparable | 0/10 |
| Previous prompt | `05dca1f7` | 26/26 | 13/26 (50%) | 7/9 | 0/10 |
| One cause, without the check | `05dca1f7` | 20/20 | 16/20 (80%) | 9/9 | 0/10 |
| Same, sections reversed | `05dca1f7` | 20/20 | 10/20 (50%) | 9/9 | 0/10 |
| **Implemented** (`v4`) | `cc1e01d4` | 18/18 | 13/18 (72%) | 7/10 | 1/10 |
| **Implemented** (`v4`) | `05dca1f7` | 18/18 | 14/17 kept (82%) | 8/9 | 1/10 |
| No model: best section by similarity to the cause | `cc1e01d4` | 10/10 | 9/10 (90%) | 9/10 | none possible |
| No model: best section by similarity to the cause | `05dca1f7` | 10/10 | 9/10 (90%) | 9/9 | none possible |

Retrieval relevance doesn't depend on the prompt. With the rules' answer in the query, the right guide was in the top 3 for 10/10 (`cc1e01d4`) and 9/10 (`05dca1f7`), and first for 7/10 in both. Top-1 root cause stayed 10/10 in both batches, because the rules decide it.

A grading variant, which asked for true or false on each section, was rejected on the tuning batch: relevance 5/10 and the right guide cited in 3/10.

## The cause check

A citation is now kept only if it is a retrieved section and its text is similar enough to a description of the cited cause (at least 0.45). If the check is missing or fails, the citation is not shown. The threshold comes from comparing all 15 causes with every guide section, not from incidents: 0.45 keeps 82% of right pairs and 6% of wrong ones.

- It rejected 1 of 36 citations in the implemented runs, because the model now cites only for the rules' cause, and retrieval has already narrowed the sections.
- It lets some wrong citations through: on `pod_crash` it kept a CrashLoopBackOff section.
- On the previous prompt it had more to do, raising relevance from 50% to 81%, at the cost of the right guide in 2 fewer incidents than the one-cause prompt.

## The `test` document

`upload:test.txt`, titled `test`, is a short, sensible database troubleshooting note. It was left in place.

| | `cc1e01d4` | `05dca1f7` |
|---|---|---|
| Incidents retrieving it | 2 | 3 |
| Right guide first, with / without it (tested in the sandbox only) | 7 / 8 | 7 / 8 |
| Right guide in top 3, with / without it | 10 / 10 | 9 / 9 |
| Kept as a citation (`database_failure`) | 1 | 1 |

It pushes the proper guide off first place on `database_failure` and takes a slot on `http_500`, but never removes the right guide from the top 3. The labels count its citation as wrong, although its text does concern databases. Counting it as right would give 14/18 and 15/17.

## Limits

- **Tuning:** the retrieval query and the choice of variant used `cc1e01d4`. `05dca1f7` was held back, but it repeats the same 10 scenarios with different saved evidence, so it is not a test on new kinds of failure.
- **Same author:** the guides, the faults, the rules and the relevance labels were written together, and the labels are one person's judgement.
- **Rules:** they are right on all 20 incidents. Where they are wrong, retrieval and citations would follow them.
- **Sample size:** 20 incidents on one laptop. These are counts, not general accuracy figures.
- **Targets:** they measured results, not whether the model reads the sections. The reversal test was added to check that, and it failed.

## Run problems

- **Model failures:** `cpu_pressure` failed once at the output limit, a new cut-off for this prompt, and once because `llama-server` did not start within Ollama's timeout. Both fell back to rules.
- **Stalls:** on `05dca1f7`, one call took 3.0 hours and the next 2.8 hours, and an earlier experiment call took 31 minutes, against about 35 s normally. The cause is unconfirmed; the laptop sleeping or running short of memory are the likeliest explanations. The batch's mean time of 2,105 s is therefore meaningless. Median times were 32 s and 37 s, against 63 s for the previous version.
