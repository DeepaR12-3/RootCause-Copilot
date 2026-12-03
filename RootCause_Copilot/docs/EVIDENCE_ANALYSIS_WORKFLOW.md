# RootCause Copilot: Evidence-to-Analysis Workflow

This document explains the verified local incident workflow used by RootCause Copilot. It separates the project’s actual implementation from claims that require external infrastructure such as a real Kubernetes cluster or a live Ollama model.

## 1. Workflow overview

The project is designed around the following flow:

1. Metrics and runtime health are collected.
2. The system detects an incident.
3. Evidence is frozen before deeper analysis.
4. Root-cause analysis ranks likely causes.
5. Recommendations are generated for human review.
6. A person approves or rejects the action before execution.
7. Recovery status is checked after execution when the runtime exposes that information.

This is a local, evidence-first workflow intended to avoid making diagnoses from noisy live data.

## 2. Metrics collection

The local runtime and monitoring stack collect information from:
- runtime state
- sample service health
- Prometheus metrics
- trace output
- database and service status

The project uses local monitoring and local sample services instead of a real cluster deployment. Metrics are collected by the backend and by the local runtime stack started by the project scripts.

The runtime is intentionally small and lightweight. The scripts keep the monitoring and analysis stack separate from the model so the project can run on limited hardware.

## 3. Incident detection

Incident detection happens when the project sees runtime symptoms such as:
- service health problems
- error spikes
- database unavailability
- memory pressure or runtime faults
- unhealthy status in the local sample application

The detection logic is rule-based and is connected to the project’s runtime observations. It is not a generic ML detector. It uses the local evidence stream and the configured detection thresholds to create an incident record.

The project intentionally distinguishes observed fault conditions from later diagnosis and explanation.

## 4. Evidence capture

Evidence is captured before the project performs deeper analysis.

This matters because:
- it prevents the diagnosis step from contaminating the evidence itself
- it preserves a reviewable record of the incident
- it allows the same incident to be re-analysed after a model or rule change

The project stores evidence in the PostgreSQL project database. The data is then treated as frozen evidence for diagnosis.

In plain terms: the system records what happened, then analyses that recorded snapshot.

## 5. Root-cause analysis

Root-cause analysis is performed in two parts.

### Rule-based diagnosis

The rule engine looks at known symptom patterns and ranks likely causes. This is deterministic and is the baseline for the investigation.

This part:
- checks the captured evidence
- compares against known patterns
- ranks likely root causes
- produces candidate explanations and suggested actions

This is the project’s primary analytical baseline.

### AI and RAG assistance

The model and retrieval layer are separate from the rule system.

The project uses:
- a local Ollama client for model interaction
- a vector-store retrieval pipeline for relevant guidance and previous knowledge
- a validation step to ensure citations are real and not invented

The important design principle is:
- the rules still determine the base ranking
- the model may add an explanation or review the rule result
- the model does not silently replace the rule result

The local model is therefore an explanation and context component, not the sole authority on the diagnosis.

## 6. Recommendations and human approval

After the likely cause is ranked, the project proposes recommended actions based on the allowlist and the root cause. The recommendations are intentionally constrained.

Project behavior:
- a recommendation is proposed from a fixed set of known action types
- a user must approve the action
- execution is checked against the allowlist and runtime rules
- the action is not treated as successful merely because it was executed
- the runtime is asked to report health or readiness status after the action

This is the human approval and verification model used by the project. The project does not allow arbitrary shell commands or free-form operations.

## 7. Distinguishing rule diagnosis from AI/RAG support

The project intentionally separates the roles:

### Rule-based diagnosis
- deterministic
- based on evidence and known symptom patterns
- used as the ranking baseline
- does not rely on the model to decide the answer

### AI/RAG assistance
- optional explanation layer
- local retrieval of relevant knowledge
- language explanation of the ranked issue
- validation of citations and document references

The AI model does not replace evidence collection, rule ranking, or the human approval gate.

## 8. End-to-end local workflow

This is the verified local workflow the project is designed to support:

1. Start the minimal required project services.
2. Confirm the backend and local stack are responding.
3. Trigger a fault in the local sample environment.
4. Observe the incident and the relevant metrics.
5. Freeze evidence before analysis.
6. Run through the rules-based diagnosis.
7. If the model is available, run AI/RAG-assisted analysis.
8. Review the ranked causes and recommendations.
9. Approve a safe remediation action.
10. Check the result and runtime recovery status.
11. Stop the stack when finished.

## 9. Important limitations

The project cannot claim the following without separate verification:
- a live Kubernetes deployment to a real cluster
- a fully tested production deployment path
- a live Ollama evaluation on every machine
- a proven real remediation on a production service

The repository is designed for a local demonstration and a small, reproducible local environment, not a production cluster guarantee.

## 10. Practical summary

For a local demonstration, the correct mental model is:
- the project watches a small local sample app
- it records real evidence before deciding a cause
- the rules rank the likely issue
- the AI/RAG layer adds guidance and explanation
- a human approves the action
- the runtime reports whether the service recovered

This is the project’s core design: evidence-first, human-checked, and local-first.
