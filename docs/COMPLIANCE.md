# Release candidate requirements status

StatusNeo HR confirmed all three application patterns. [ADR 0013](decisions/0013-require-all-three-options.md)
updates the scope. The public substitute corpus for Option A remains an open
question. [Open questions](OPEN_QUESTIONS.md)

Original Option A evidence keys:

- **Backend** — full candidate suite on disposable PostgreSQL 16,
  `518 passed, 1 warning in 12.12s`. This includes the migration and locking tests.
- **Focused** — architecture, policy, snapshot, release examples and dataset tests,
  `55 passed, 1 warning in 1.50s`.
- **Bot** — `58 passed, 1 warning in 0.68s` from the independent reviewer.
- **Dashboard** — `Tests 26 passed (26)` plus the production build. The navigation
  also has Workspace D's Chromium rehearsal with local synthetic targets.

| ID | Status | Evidence or remaining work |
|---|---|---|
| R-01 | Verified in production | [Live v2 report](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb) confirms the deployed evaluator, target and dashboard at `be92682`. |
| R-02 | Verified locally | Focused architecture suite and Backend classifier plugin integration exercise the same evaluator without a core change. |
| R-03 | Verified locally | Backend dataset lifecycle, tampering and PostgreSQL lock tests. Focused dataset checksum pin. |
| R-04 | Verified locally | Backend review and publication tests, stale-review and publication probes, and Dashboard review cases. |
| R-05 | Verified locally | Backend stores separate observations, results, metrics and decisions and tests interruption recovery. |
| R-06 | Verified locally | Backend orchestrator and stored evidence reference tests. Dashboard evidence path. |
| R-07 | Verified locally | Backend aggregation and certification tests exclude N/A and fail a gate with insufficient evidence. |
| R-08 | Verified locally | Backend connector and check exception tests, zero-error gate and blank-response examples. |
| R-09 | Verified locally | Backend p50/p95 aggregation test and Dashboard successful-call latency labels. |
| R-10 | Verified locally | Focused policy validation, old checksum pins and same-v2 pass and refusal failure on the same dataset. |
| R-11 | Verified locally | Backend CLI suite covers certified exit 0, non-certified exit 1 and unavailable verdict exit 2. |
| R-12 | Verified locally | Dashboard two-click q23 navigation and Backend report/observation tests. The production walkthrough reached historical q23 evidence in two clicks. |
| R-13 | Verified locally | Focused import boundary suite and generic contracts. |
| R-14 | Verified locally | Backend missing-evidence, aggregation and classifier tests. |
| R-15 | Verified for deterministic replay | Backend seeded replay, frozen policy and versioned manifest tests. Fresh hosted LLM calls and measured latency may vary. |
| R-16 | Verified locally | Backend interval, borderline and low-confidence tests. Dashboard displays gate and metric intervals. |
| R-17 | Verified in production | Bot health showed the pinned model and provider. The live v2 run used the deployed model across all 45 cases. |
| R-18 | Verified locally | Focused controlled RAG and Backend classifier checks compute the scores in code. The LLM generates target answers. |
| R-A1 | Partial | Bot verifies retrieval and answer payloads. Uses 38 public CC0 Clef handbook documents. The brief's promised corpus was unavailable to this project. |
| R-A2 | Verified locally | Backend RAG checks and Focused v2 examples cover document-label precision, recall and MRR. |
| R-A3 | Verified locally | Backend refusal checks cover answerability strata and the Focused same-policy fail control. |
| R-A4 | Verified locally | Focused dataset tests verify 45 reviewed questions, including 11 unanswerable, and the published checksum. |
| R-A5 | Verified locally | Backend recall failure test names retrieved and missed documents. Dashboard shows the stored explanation and evidence. |
| R-B1 | Endpoint deployed; authorized wire smoke verified locally | [Scoped synthetic FAQ and native chat-completions endpoint](../applications/assistant_demo/README.md). |
| R-B2 | Verified locally | [Generic OpenAI-compatible streaming connector](../backend/app/plugins/conversation/README.md) with exact endpoint-bound bearer references and SSE validation. |
| R-B3 | Verified locally | Seeded input variants and history of actual assistant replies are exercised in connector tests. |
| R-B4 | Verified locally | Deterministic goal and refusal checks, TTFT p50/p95, and compatible policy and transcript evidence in the dashboard. |
| R-B5 | Local replay verified; production review pending | A fixed stream replay yields identical content verdicts. The [24-case dataset](https://ai-eval-dashboard.onrender.com/#/versions/c7a3fa0825f74ceead4693868378613b) needs human review and publication before two live runs. |
| R-C1 | Prediction endpoints verified live; human review pending | [Independent training and split provenance](../applications/credit_demo/README.md). The [200-case test draft](https://ai-eval-dashboard.onrender.com/#/versions/94d636fc0e5b4d26bb2d6aca761d7c42) needs human review. |
| R-C2 | Verified locally | AUC, F1 and accuracy with seeded 95% bootstrap intervals. The original case-level accuracy provides per-case evidence. |
| R-C3 | Verified locally | Brier score with a seeded bootstrap interval and reliability bins. |
| R-C4 | Verified locally | Selection-rate ratio and equal-opportunity gap on the configured age group. Both checks report N/A when the attribute is undeclared. |
| R-C5 | Verified locally | PSI on the score distribution against each model's separate validation reference. |
| D-1 | Three patterns deployed; B and C certification pending | [Live evaluator](https://ai-eval-api-y9jf.onrender.com/health) lists three plugins and policies. [Combined B/C target](https://ai-eval-pattern-targets.onrender.com/health) reports both model artifacts, the pinned chat model and prompt, and configured auth. |
| D-2 | Complete | [Technical documentation](TECHNICAL.md) records scope, data, flow and trade-offs. |
| D-3 | Complete | [Architecture diagrams](ARCHITECTURE_DIAGRAM.md) parsed in Workspace D. Final integration retained the diagram source. |
| D-4 | Complete | [AI log](../AI_LOG.md) records tools, ten consequential prompts, human decisions and the evidence behind AI corrections. |
| D-5 | Complete | [Reflection](REFLECTION.md) chooses evaluation uncertainty and records a scope trade-off and a proposed improvement. |
| D-6 | Walkthrough verified | [Demo runbook](../.plans/demo-runbook.md) and a verified production walkthrough. The live reviewer session remains to be delivered. |
| S-1 | Reviewer access pending | README includes the live v2 certification, two live case links, historical rejection, local control runs and setup instructions. |

The B and C implementations use the same evaluator and review workflow.
Live certification requires human review of both new test sets and publication
before the evaluator will execute them. The reviewer session remains pending.

## Rollout verification

- Render deployed `d8432cf` for the evaluator, dashboard and demo targets. The
  evaluator registered all three new applications and restricts the conversation
  credential to the exact chat endpoint. That endpoint returned HTTP 401
  anonymously. An authorized local two-turn stream through the actual provider
  and connector returned the pinned model and measured TTFT for each turn.
- Each live prediction endpoint returned HTTP 200 for a smoke input from the
  training partition and reported the expected distinct artifact hash. These
  requests verify serving and provenance.
- The [historical Option A decision](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb)
  remains certified with its original dataset and policy checksums. The current
  RAG target reports the same corpus, pinned model and bearer authentication.
  Source comparison found no change to the core or the Option A target, plugin,
  dataset or policy.
- Both draft payloads and their per-case review digests match the committed
  JSONL. The live API returned HTTP 409 when asked to run either draft. No
  certification was claimed for these datasets.
- The live catalogue serves `conversation-release` v1
  (`sha256:697f05bfec1f954a2713914679b750657f385221b8105401915f9ebf6031101d`)
  and `classifier-release` v1
  (`sha256:ebd8f263d685860a8ec3ffb0d79a06232f10e8479fd9c7bfea1659c01de401a9`).
- Disposable local fixtures completed the entire evaluator API flow with the
  real conversation stream and both exported model endpoints. All three reports
  stored the expected metrics and checksums with zero execution errors.
- The final code run passed [GitHub CI](https://github.com/avisharma444/ai-eval-platform/actions/runs/46307508313).
  Linux passed the backend, target and frontend suites. Mutation testing caught
  all 98 mutations, with 97 failing tests and one collection/import failure.
  The local run with disposable PostgreSQL reported
  `609 passed, 1 warning in 10.29s` in the backend and 122 passing target tests.
  The frontend reported `Tests  28 passed (28)` and built successfully.
