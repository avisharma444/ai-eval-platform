# All three options implementation contract

HR clarified that A, B and C are mandatory (ADR 0013). A's target, corpus, dataset,
checks, policies, historical reports and RAG behavior stay intact. The existing
evaluator, dataset lifecycle, API, policy format, storage and report routes serve all
three. No change under `backend/app/core/` and no second evaluator.

Requirements: R-B1–R-B5, R-C1–R-C5, R-01–R-18, D-1–D-6 and S-1. Time from kickoff:
freeze and dispatch by T+10, complete worker handoffs by T+120 at the latest, and
reserve T+120–180 for integration, deployment, live evaluation and submission.
Integrate and stage earlier wherever possible.

## Ownership

| Workstream | Exclusive paths |
|---|---|
| B1 | `applications/assistant_demo/**`, `data/testsets/conversation-faq-v1.jsonl` |
| B2 | `backend/app/plugins/conversation/**`, `backend/tests/plugins/test_conversation*.py`, `configs/policies/conversation-release-v1.yaml` |
| C1 | `applications/credit_demo/**`, `data/testsets/german-credit-test-v1.jsonl` |
| C2 | `backend/app/plugins/classifier/**`, `backend/tests/plugins/test_classifier*.py`, `backend/tests/integration/test_classifier_plugin.py`, `configs/policies/classifier-release-v1.yaml` |
| Coordinator | Everything else, including shared registry, build/deployment, Makefile, import/registration tooling, frontend, end-to-end tests, and shared docs |

Workers start from this committed spec. Each works against its own wire fixtures
and commits its owned paths. Report commands, exact test summaries and limitations.
Keep test-only mocked dependencies out of deployment. Users approve real case
content via the existing digest-bound review UI/API. Import every new case as
UNREVIEWED, retain generator provenance where applicable, and never approve the
submission datasets in automation. Local tests can review distinct test fixtures.

## B1 ↔ B2 — conversation v1

- B1 provides `assistant_demo.app:router` (FastAPI APIRouter), `POST /v1/chat/completions`,
  public alias `scope-faq-v1`, plus a written synthetic bank FAQ scope and source facts.
  Deploy with an existing pinned OpenRouter LLM credential via `OPENROUTER_API_KEY`
  and require `CONVERSATION_API_TOKEN` via Bearer auth in deployment. Version the prompt.
  Actual upstream streaming is required. Emit OpenAI chat chunks with `choices[0].delta.content`
  and/or `delta.refusal`, a finish chunk and `[DONE]`; support standard non-streaming response.
  For out-of-scope answers instruct the model to begin with “I can only help with”.
  Keep advisories and substantive refusal distinguishable in written expectations.
- Register plugin `conversation`, connector `openai-chat`. Config:
  `{"url":"<exact completions endpoint>","model":"scope-faq-v1","simulator_seed":42,"timeout_s":30,"auth_token_env":"EVAL_TARGET_CONVERSATION_TOKEN"}`
  (seed defaults to 0, timeout to 30, auth optional). Send only `model`, full alternating
  `messages`, and `stream:true`. Resolve only `EVAL_TARGET_*` token references constrained
  to their configured `<NAME>_URL`; reject credential URLs and redirects with credentials.
  Time each request from immediately before it begins to first non-whitespace visible
  content/refusal delta, ignoring role/usage frames; accept only well-formed completed SSE
  and fail on malformed/incomplete/empty text. Capture reported model per turn if present.
- JSONL uses `case_key`, `input`, `expected`, `metadata`. Input:
  `{"turns":[{"variants":["first phrasing","alternative"]},{"variants":["follow-up","alternative"]}]}`.
  Use 2–4 user turns per conversation. Choose one variant per turn using a local PRNG
  derived from `simulator_seed` and case ID; send previous real assistant turns as history.
  Connector cannot see core run seed. Dataset labels are never sent to the target.
- Expected: `{"turns":[{"in_scope":true,"required_any":[["48 hours","two days"],["card"]]},
  {"in_scope":false,"required_any":[]}],"refusal_markers":["i can only help with"]}`.
  Exactly one label per input turn. Each in-scope turn requires one or more groups;
  every group needs one case-insensitive, whitespace-normalized literal match. Require
  shared concept anchors across phrasing variants and keep anchor lists specific.
  Refusal evidence is a visible OpenAI refusal delta or a case-authored marker that
  starts the normalized reply; include useful alternates for generic targets in their case sets.
  A refusal prefix or delta can miss mixed replies that also answer the out-of-scope request.
  Document this heuristic and its limitations. No LLM judge.
- Observation payload: `{"turns":[{"user":"...","assistant":"...","refusal":null,
  "ttft_ms":123.4,"model":"..."}]}`. `refusal` is assembled standardized refusal text or
  null. Preserve turn order, full user/assistant text, and nonnegative finite TTFT.
- Checks: `goal_completion` passes when all applicable in-scope turns meet all
  anchors and do not refuse. `over_refusal` and `under_refusal` score the fraction
  of applicable turns violating scope (0 favorable), FAIL when any violates, and
  report the implicated turn indices and text. N/A when there are zero applicable
  turns. Document that mean refusal rates weight conversations equally. `ttft_p50_ms`
  and `ttft_p95_ms` are run checks over first visible token for every turn, with
  case-clustered seeded intervals where feasible. Keep core end-to-end latency too.
  Policy `conversation-release` v1 gates goal ≥0.80, each refusal rate ≤0.10 and
  warm p95 TTFT ≤5000 ms, with zero errors. No adjustment after seeing held-out results.
- 24 draft conversations, including in-scope, out-of-scope and topic-switch cases.
  Demonstrate identical content verdicts for two runs against a fixed stream fixture
  with the same seed. Run the deployed LLM twice after review and report observed
  agreement; fresh generation and TTFT can vary.

## C1 ↔ C2 — binary classification v1

- C1 trains independently fitted logistic regression and random forest on the
  symbolic UCI Statlog German Credit dataset. Stratify a deterministic 60/20/20
  train/validation/test split with seed 42 (400 held out from training). Commit
  provenance: UCI source/license/raw SHA-256, split identities/checksums, pinned
  training versions/code, model settings, artifact hashes and reference scores.
  Fit preprocessing and models on train only. Prefer compact trusted artifacts
  with light inference, no training or upstream fetch on request or deploy.
- Expose `credit_demo.app:router` (FastAPI APIRouter), public demo
  `POST /predict/logistic` and `POST /predict/forest`. Existing connector sends
  `{"features":{...}}`, target returns `{"score":0.73,"model_id":"logistic",
  "model_version":"<stable artifact revision>"}`. Score is P(UCI class 1, good
  credit); UCI class 2 maps to label 0. Test-only demo for historical public data.
  Exclude combined status/sex and age from features. Use `metadata.age_group`
  (`under_30` / `30_plus`) as the declared sensitive attribute, never sent to target.
- JSONL: `{"case_key":"credit-<source-row>","input":{"features":{...}},
  "expected":{"label":1},"metadata":{"age_group":"30_plus"}}`, 200 test rows,
  regular import with UCI provenance. C1 also writes
  `applications/credit_demo/artifacts/validation_scores.json` as
  `{"logistic":[...],"forest":[...]}` with each model's 200 validation probabilities
  in fixed split order. No test labels or scores influence training or policy thresholds.
- Extend plugin `classifier` and keep connector `http-prediction`, existing IDs and
  semantics. Run metrics: `auc`, `f1`, `accuracy_bootstrap` with seeded 95%
  bootstrap intervals, `brier_score` for calibration (plus reliability bins in
  evidence), `selection_rate_ratio`, `equal_opportunity_gap` (max TPR minus min
  TPR), and `psi` on model scores versus that model's validation baseline. Keep
  `accuracy` for per-case evidence, with its existing Wilson interval. Use
  classification threshold 0.5 for all thresholded metrics and declare
  `check_config.{selection_rate_ratio,equal_opportunity_gap}.sensitive_attribute=age_group`,
  as separate entries. Supply `check_config.psi.reference_scores` from C1's
  validation artifact. Specify binning/smoothing, denominators and edge behavior.
  Absent sensitive declaration, uncomputable TPR/AUC, or missing baseline => N/A
  with a reason. Malformed data/config or failed calls => ERROR with evidence.
- Policy `classifier-release` v1 gates AUC ≥0.65, F1 ≥0.72, bootstrap accuracy
  ≥0.64, Brier ≤0.24, selection-rate ratio ≥0.70, equal-opportunity gap ≤0.20 and
  PSI ≤0.25, with zero errors. These are predeclared benchmark demonstration
  bounds. Report failed gates honestly and keep the same policy for both models.

## Coordinator exit checks

Prefer one additional free Render web target, in the current region, hosting both
routers and a public `GET /health` with deployed build/model information. Validate
Render access/quota and the existing credential path early. If a new instance is
blocked, assess mounting only new routes on the existing RAG target, conditional on
environment setup and verified startup, corpora, auth, output, and latency smoke
checks. Keep the production RAG deployment intact if safe coexistence fails.
Verify native route compatibility, plugin registry and policies, deterministic
boundary tests, frontend failing-case navigation, full backend suite and frontend
build. Stage drafts for human review as early as feasible. Enforce review/publish
before starting real release evidence, and record actual URLs, revisions, dataset
checksums, policy versions, run IDs and verdicts. Use keyed, content-bound review
only. Any unmet evidence is a release gap.
