// Shapes returned by the evaluation API (backend/app/api). Plugin-defined content
// (case input, expected, observation payload) stays `unknown`-ish JSON: the dashboard
// renders it generically, with extra detail only where a known field is present.

export type Verdict = "PASS" | "FAIL" | "NOT_APPLICABLE" | "ERROR";
export type RunStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "INTERRUPTED";
export type Json = Record<string, unknown>;

export interface Interval {
  low: number;
  high: number;
  confidence?: number;
  method?: string;
}

export interface Gate {
  metric: string;
  threshold: string;
  status: "PASS" | "FAIL" | "INSUFFICIENT_EVIDENCE";
  observed: number | null;
  interval: Interval | null;
  borderline: boolean;
  low_confidence: boolean;
  reason: string;
}

export interface Decision {
  status: "CERTIFIED" | "NOT_CERTIFIED";
  exit_code: number;
  policy: { name: string; version: string; checksum: string };
  gates: Gate[];
  reasons: string[];
}

export interface Metric {
  metric_id: string;
  status: string;
  value: number | null;
  interval: Interval | null;
  n: number;
  counts: Partial<Record<Verdict, number>>;
  pass_rate: number | null;
  error_rate: number | null;
  low_confidence: boolean;
  notes: string[];
}

export interface RunSummary {
  id: string;
  status: RunStatus;
  exit_code: number | null;
  application: { id: string; name: string };
  dataset: { version_id: string; dataset_id: string; name: string; number: number; checksum: string };
  policy: { name: string; version: string; checksum: string; scope?: string | null };
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  failure_reason: string | null;
  decision: Decision | null;
}

export interface Warmup {
  url: string;
  status_code: number | null;
  error: string | null;
  attempts?: number;
  seconds: number;
}

export interface CheckResult {
  check_id: string;
  case_key: string | null;
  verdict: Verdict;
  score: number | null;
  interval: Interval | null;
  reason: string;
  evidence: Json;
  observation_ref: string | null;
  observation_url: string | null;
}

export interface RunManifest extends Json {
  core_version?: string;
  evaluator_revision?: string | null;
  target_revision?: string | null;
}

export interface Report {
  run: RunSummary;
  complete: boolean;
  decision: Decision | null;
  warmup: Warmup | null;
  manifest: RunManifest | null;
  metrics: Metric[];
  verdict_counts: Record<Verdict, number>;
  failures: CheckResult[];
}

export interface Observation {
  run_id: string;
  case_key: string;
  position: number;
  payload: Json | null;
  latency_ms: number | null;
  error: string | null;
  metadata: Json;
}

export interface Review {
  status: "UNREVIEWED" | "APPROVED" | "REJECTED";
  by: string | null;
  at: string | null;
  note: string | null;
}

export interface Case {
  id: string;
  case_key: string;
  position: number;
  input: Json;
  expected: Json | null;
  metadata: Json;
  // SHA-256 of {id, input, expected, metadata} as stored; a review sends it back (ADR 0011)
  content_sha256: string;
  origin: "MANUAL" | "GENERATED" | "IMPORTED";
  generator: Json | null;
  review: Review;
}

export interface VersionSummary {
  id: string;
  dataset_id: string;
  number: number;
  status: "DRAFT" | "PUBLISHED";
  checksum: string | null;
  case_count: number;
  unreviewed: number;
  published_at: string | null;
  published_by: string | null;
}

export interface Version extends VersionSummary {
  cases: Case[];
}

export interface Dataset {
  id: string;
  name: string;
  plugin_id: string;
  description: string;
  versions: VersionSummary[];
}

export interface Application {
  id: string;
  name: string;
  plugin_id: string;
  connector_id: string;
  connector_config: Json;
  check_ids: string[] | null;
  warmup_url: string | null;
  description: string;
}

export interface Plugin {
  id: string;
  checks: { id: string }[];
}

export interface Policy {
  name: string;
  version: string;
  checksum: string;
  scope?: string | null;
  gates: { metric: string; min: number | null; max: number | null }[];
}
