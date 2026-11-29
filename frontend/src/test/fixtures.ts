// Fixtures shaped like the live API's replies (run 667702c8 on the reviewed set).
import type { Case, Observation, Report, RunSummary, Version } from "../types";

export const RUN: RunSummary = {
  id: "R1",
  status: "COMPLETED",
  exit_code: 1,
  application: { id: "A1", name: "clef-rag-bot" },
  dataset: { version_id: "V1", dataset_id: "D1", name: "rag-policy-v1", number: 1, checksum: "sha256:21cd360e" },
  policy: { name: "rag-illustrative", version: "0", checksum: "sha256:770e4868", scope: null },
  created_at: "2026-11-28T10:52:00Z",
  started_at: "2026-11-28T10:52:01Z",
  finished_at: "2026-11-28T10:52:33Z",
  failure_reason: null,
  decision: {
    status: "NOT_CERTIFIED",
    exit_code: 1,
    policy: { name: "rag-illustrative", version: "0", checksum: "sha256:770e4868" },
    gates: [
      { metric: "context_recall", threshold: ">= 0.8", status: "PASS", observed: 0.985,
        interval: { low: 0.956, high: 1 }, borderline: false, low_confidence: false,
        reason: "context_recall = 0.9853 meets >= 0.8" },
      { metric: "latency_p95_ms", threshold: "<= 2000", status: "FAIL", observed: 3142.9,
        interval: null, borderline: false, low_confidence: false,
        reason: "latency_p95_ms = 3143 breaks the maximum 2000" },
    ],
    reasons: ["latency_p95_ms = 3143 breaks the maximum 2000"],
  },
};

const RECALL_FAILURE =
  "retrieved 5 chunks from 'Working Remotely' and none from 'vacation-and-sick-leave', which holds the answer";

export const REPORT: Report = {
  run: RUN,
  complete: true,
  decision: RUN.decision,
  warmup: { url: "https://bot.test/health", status_code: 200, error: null, attempts: 1, seconds: 0.26 },
  manifest: { seed: 7, dataset_checksum: "sha256:21cd360e", core_version: "0.1.0" },
  metrics: [
    { metric_id: "context_recall", status: "OK", value: 0.985, interval: { low: 0.956, high: 1 }, n: 34,
      counts: { PASS: 33, FAIL: 1, NOT_APPLICABLE: 11, ERROR: 0 }, pass_rate: 0.97, error_rate: 0,
      low_confidence: false, notes: [] },
    { metric_id: "latency_p95_ms", status: "OK", value: 3142.9, interval: null, n: 45, counts: {},
      pass_rate: null, error_rate: null, low_confidence: false, notes: [] },
  ],
  verdict_counts: { PASS: 146, FAIL: 1, NOT_APPLICABLE: 33, ERROR: 0 },
  failures: [
    { check_id: "context_recall", case_key: "q23", verdict: "FAIL", score: 0.5, interval: null,
      reason: RECALL_FAILURE, evidence: { missing: ["vacation-and-sick-leave"] },
      observation_ref: "observation:q23", observation_url: "/runs/R1/observations/q23" },
  ],
};

export const OBSERVATION: Observation = {
  run_id: "R1",
  case_key: "q23",
  position: 22,
  latency_ms: 2210.4,
  error: null,
  metadata: {},
  payload: {
    answer: "Give the team at least 7 days' notice before extended remote work.",
    refused: false,
    contexts: [
      { chunk_id: "working-remotely#2", doc_id: "working-remotely", title: "Working Remotely",
        text: "You should give everyone on the team as much notice as possible, but at least 7 days.",
        score: 8.31 },
    ],
  },
};

export const CASE_RESULTS = [
  { ...REPORT.failures[0] },
  { check_id: "refusal_correctness", case_key: "q23", verdict: "PASS", score: 1, interval: null,
    reason: "answered an answerable question", evidence: {}, observation_ref: "observation:q23",
    observation_url: "/runs/R1/observations/q23" },
];

export function caseRecord(key: string, status: Case["review"]["status"] = "UNREVIEWED"): Case {
  return {
    id: `C-${key}`,
    case_key: key,
    position: 0,
    input: { question: `Question ${key}?` },
    expected: { answerable: true, relevant_doc_ids: ["working-remotely"], reference_answer: `Answer ${key}` },
    metadata: { kind: "single-doc" },
    content_sha256: `sha256:digest-of-${key}`,
    origin: "GENERATED",
    generator: { model: "claude-opus-5-5" },
    review: { status, by: status === "UNREVIEWED" ? null : "Avi Sharma", at: null, note: null },
  };
}

export const PUBLISHED_VERSION: Version = {
  id: "V1", dataset_id: "D1", number: 1, status: "PUBLISHED", checksum: "sha256:21cd360e",
  case_count: 1, unreviewed: 0, published_at: "2026-11-28T10:45:06Z", published_by: "Avi Sharma",
  cases: [{
    ...caseRecord("q23", "APPROVED"),
    input: { question: "How much notice must I give the team before a vacation, and before an extended remote work period?" },
    expected: { answerable: true, relevant_doc_ids: ["vacation-and-sick-leave", "working-remotely"],
                reference_answer: "Vacation: a week ahead. Remote work: at least 7 days." },
  }],
};
