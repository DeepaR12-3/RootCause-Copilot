export type Severity = "info" | "warning" | "critical";

export interface Pod {
  name: string;
  service: string;
  namespace: string;
  status: string;
  ready: boolean;
  restart_count: number;
  last_exit: { exit_code: number; reason: string; finished_at: string } | null;
  started_at: string | null;
  node: string | null;
  memory_bytes: number | null;
  memory_limit_mb: number | null;
}

export interface ServiceMetrics {
  service: string;
  up: number | null;
  cpu_percent: number | null;
  memory_bytes: number | null;
  memory_limit_bytes: number | null;
  request_rate: number | null;
  error_ratio: number | null;
  latency_p95: number | null;
}

export interface ClusterOverview {
  runtime: string;
  nodes: { name: string; ready: boolean; kubelet_version: string | null; detail: string | null }[];
  namespaces: string[];
  pods: Pod[];
  deployments: { name: string; namespace: string; replicas: number; ready_replicas: number }[];
  metrics: Record<string, ServiceMetrics>;
  metrics_error: string | null;
  topology: Record<string, string[]>;
  healthy_pods: number;
  total_pods: number;
}

export interface ClusterEvent {
  time: string;
  service: string;
  type: string;
  reason: string;
  message: string;
}

export interface Incident {
  id: string;
  title: string;
  type: string;
  severity: Severity;
  status: "open" | "resolved";
  service_name: string;
  affected_services: string[];
  signals: { type: string; service: string; message: string; count: number }[];
  detected_at: string;
  resolved_at: string | null;
  evidence_collected_at: string | null;
  validated_for_kb: boolean;
  evidence_count?: number;
  diagnoses?: DiagnosisSummary[];
}

export interface DiagnosisSummary {
  id: string;
  mode: "rules" | "llm" | "combined";
  status: "queued" | "running" | "done" | "failed";
  model_name: string | null;
  undetermined: boolean;
  summary: string | null;
  llm_status: string | null;
  duration_ms: number | null;
  created_at: string;
  error: string | null;
}

export interface Evidence {
  id: string;
  incident_id: string;
  source: string;
  evidence_type: string;
  service_name: string;
  observed_at: string;
  severity: string;
  description: string;
  content: string;
  metadata: Record<string, unknown>;
}

export interface RemediationAction {
  id: string;
  action_type: string;
  target: string;
  parameters: Record<string, unknown>;
  risk: string;
  explanation: string;
  status: string;
  result: Record<string, unknown> | null;
}

export interface Hypothesis {
  id: string;
  rank: number;
  cause_category: string;
  cause_label: string | null;
  title: string;
  explanation: string;
  support_level: "strong" | "moderate" | "weak";
  origin: string;
  supporting_evidence: Evidence[];
  conflicting_evidence: Evidence[];
  documents: { chunk_id: number; title: string; source: string; heading: string | null; text: string }[];
  actions: RemediationAction[];
}

export interface Diagnosis extends DiagnosisSummary {
  facts: { text: string; evidence_id: string; source: string }[];
  inferences: string[];
  hypotheses: Hypothesis[];
  related_guide_section: { chunk_id: number; title: string; heading: string | null; source: string } | null;
  validator_report: {
    removed_citations?: string[];
    rejected_documents?: { citation: string; reason: string }[];
    removed_hypotheses?: { cause?: string; reason: string }[];
    retrieved?: { chunk_id: number; title: string; source: string; heading: string | null; score: number }[];
    llm_error?: string;
    llm_seconds?: number;
  };
}

export interface TraceSummary {
  trace_id: string;
  root: string;
  service: string;
  start: number;
  duration_ms: number;
  error: boolean;
  span_count?: number;
  spans?: { span_id: string; parent_id: string | null; name: string; service: string; start: number; end: number; error: boolean; status_message: string | null }[];
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  source: string;
  kind: string;
  license: string;
  status: "active" | "quarantined";
  quarantine_reason: string | null;
  chunks: number;
  created_at: string;
}

export interface SearchHit {
  chunk_id: number;
  title: string;
  source: string;
  heading: string | null;
  text: string;
  score: number;
}

export interface Scenario {
  id: string;
  label: string;
  description: string;
  target: string | null;
  expected_cause: string | null;
}

export interface FaultRun {
  id: string;
  scenario: string;
  runtime: string;
  status: string;
  expected_cause: string | null;
  injected_at: string;
  detected_at: string | null;
  cleared_at: string | null;
  incident_id: string | null;
  detection_delay_s: number | null;
  notes: string | null;
}

export interface LabStatus {
  running: boolean;
  current?: string;
  index?: number;
  total?: number;
  phase?: string;
}

export interface ModeSummary {
  mode: string;
  model: string | null;
  analysed: number;
  injected: number;
  top1_correct: number;
  top3_correct: number;
  top1_accuracy: number | null;
  top3_accuracy: number | null;
  top1_accuracy_all_injected: number | null;
  mean_evidence_relevance: number | null;
  mean_analysis_seconds: number | null;
  mean_time_to_diagnosis_seconds: number | null;
}

export interface EvaluationSummary {
  runtimes: string[];
  fault_runs: number;
  detected: number;
  missed: number;
  invalid_or_failed: number;
  mean_detection_delay_seconds: number | null;
  median_detection_delay_seconds: number | null;
  control_runs: number;
  false_positives: number;
  false_positive_rate: number | null;
  modes: ModeSummary[];
  per_scenario: { scenario: string; injected: number; detected: number; modes: Record<string, { top1: number; top3: number; analysed: number }> }[];
}

export interface EvaluationResult {
  id: string;
  scenario: string;
  mode: string;
  model: string;
  expected_cause: string;
  predicted_causes: string[];
  top1_correct: boolean;
  top3_correct: boolean;
  detection_delay_s: number | null;
  diagnosis_time_s: number | null;
}

export interface SystemStatus {
  runtime: string;
  kube_context: string | null;
  components: Record<string, boolean>;
  llm: { available: boolean; configured_model: string; installed: { name: string; size: number }[]; loaded: string[] };
  detection: { enabled: boolean; interval_seconds: number; last_poll: { time?: string; ok?: boolean; signals?: number; paused?: string; error?: string }; paused_for_analysis: boolean };
  knowledge: { vectors: number | null; documents: number };
}

export interface OverviewStats {
  open_by_severity: Partial<Record<Severity, number>>;
  open_total: number;
  resolved_7d: number;
  mean_time_to_resolve_seconds: number | null;
  trend: ({ day: string } & Partial<Record<Severity, number>>)[];
  by_type: { type: string; count: number }[];
  queued_analyses: number;
}

export interface Thresholds {
  cpu_percent: number;
  memory_percent: number;
  error_ratio: number;
  latency_seconds: number;
  restart_delta: number;
  host_cpu_percent: number;
  host_memory_min_mb: number;
}

export interface AuditEntry {
  id: string;
  actor: string;
  action: string;
  target: string | null;
  created_at: string;
}
