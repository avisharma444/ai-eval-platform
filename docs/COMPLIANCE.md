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
| R-01 | Verified in production | One deployed evaluator stores live results and gate evidence for all three patterns. The original Option A certification is preserved. [Release results](RELEASE_RESULTS.md) |
| R-02 | Verified locally | Focused architecture suite and Backend classifier plugin integration exercise the same evaluator without a core change. |
| R-03 | Verified locally | Backend dataset lifecycle, tampering and PostgreSQL lock tests. Focused dataset checksum pin. |
| R-04 | Verified in production | Both versions published after 224 exact-digest human approvals. Draft execution was refused before approval. [Release evidence](RELEASE_RESULTS.md) |
| R-05 | Verified in production | Four B/C runs completed with stored metrics, decisions, reasons and evidence. [Run links](RELEASE_RESULTS.md) |
| R-06 | Verified locally | Backend orchestrator and stored evidence reference tests. Dashboard evidence path. |
| R-07 | Verified locally | Backend aggregation and certification tests exclude N/A and fail a gate with insufficient evidence. |
| R-08 | Verified locally | Backend connector and check exception tests, zero-error gate and blank-response examples. |
| R-09 | Verified locally | Backend p50/p95 aggregation test and Dashboard successful-call latency labels. |
| R-10 | Verified locally | Focused policy validation, old checksum pins and same-v2 pass and refusal failure on the same dataset. |
| R-11 | Verified in production | The CLI returned 1 for both FAQ decisions and 0 for both classifier decisions and the stored Option A report. [Release results](RELEASE_RESULTS.md) |
| R-12 | Verified locally | Dashboard two-click q23 navigation and Backend report/observation tests. The production walkthrough reached historical q23 evidence in two clicks. |
| R-13 | Verified locally | Focused import boundary suite and generic contracts. |
| R-14 | Verified locally | Backend missing-evidence, aggregation and classifier tests. |
| R-15 | Observed repeatability and deterministic replay verified | The two fresh FAQ runs matched all 72 behavior verdicts and scores. Output wording and TTFT varied. Frozen classifier scores and seeded intervals were independently recomputed. [Release results](RELEASE_RESULTS.md) |
| R-16 | Verified in production | Stored Wilson and seeded bootstrap intervals, borderline goal and over-refusal gates, and a low-confidence flag for all-zero under-refusal. [Intervals](RELEASE_RESULTS.md) |
| R-17 | Verified in production | Option A and B used the deployed pinned LLM. All 66 turns completed in each of the B runs. [Release results](RELEASE_RESULTS.md) |
| R-18 | Verified locally | Focused controlled RAG and Backend classifier checks compute the scores in code. The LLM generates target answers. |
| R-A1 | Partial | Bot verifies retrieval and answer payloads. Uses 38 public CC0 Clef handbook documents. The brief's promised corpus was unavailable to this project. |
| R-A2 | Verified locally | Backend RAG checks and Focused v2 examples cover document-label precision, recall and MRR. |
| R-A3 | Verified locally | Backend refusal checks cover answerability strata and the Focused same-policy fail control. |
| R-A4 | Verified locally | Focused dataset tests verify 45 reviewed questions, including 11 unanswerable, and the published checksum. |
| R-A5 | Verified locally | Backend recall failure test names retrieved and missed documents. Dashboard shows the stored explanation and evidence. |
| R-B1 | Verified in production | The scoped FAQ served both live OpenAI-compatible streaming evaluations. [Written scope](../applications/assistant_demo/assistant_demo/scope_faq_v1.md) · [Release results](RELEASE_RESULTS.md) |
| R-B2 | Verified locally and in production | The generic connector streamed against the deployed FAQ with exact-endpoint bearer binding. Independent mock requests carried standard chat fields and conversation history. [Connector](../backend/app/plugins/conversation/README.md) |
| R-B3 | Verified in production | The seeded simulator selected identical user messages across 66 turns in each live run. [Paired runs](RELEASE_RESULTS.md#option-b-behavior-and-timing) |
| R-B4 | Verified in production | Reports contain goal completion, both refusal rates and TTFT p50/p95. Both runs failed the predeclared goal gate at 75%. [Metrics and case evidence](RELEASE_RESULTS.md#option-b-behavior-and-timing) |
| R-B5 | Verified for the observed live pair | Both runs used 24 published conversations. All 72 behavioral verdicts and scores matched. Replies changed on 24 turns and timing varied. [Paired results](RELEASE_RESULTS.md#option-b-behavior-and-timing) |
| R-C1 | Verified in production | Both independent frozen models completed the 200-case held-out evaluation. [Independent training and split provenance](../applications/credit_demo/README.md) · [Reports](RELEASE_RESULTS.md) |
| R-C2 | Verified in production | Independently recomputed AUC, F1 and accuracy and the three seeded 95% bootstrap intervals for each model. [Intervals](RELEASE_RESULTS.md#option-c-performance-calibration-fairness-and-drift) |
| R-C3 | Verified in production | Independently reproduced Brier values, seeded intervals and all ten calibration bins for each model. [Results](RELEASE_RESULTS.md#option-c-performance-calibration-fairness-and-drift) |
| R-C4 | Verified in production | Recomputed selection-rate ratio, equal-opportunity gap and group counts for both models. Local checks cover undeclared attributes. [Fairness results](RELEASE_RESULTS.md#option-c-performance-calibration-fairness-and-drift) |
| R-C5 | Verified in production | Recomputed all PSI bin contributions against each model's 200 validation probabilities. [Drift results](RELEASE_RESULTS.md#option-c-performance-calibration-fairness-and-drift) |
| D-1 | Deployed and evaluated | Option A and both Option C models certified under their respective policies. Option B completed twice and returned a negative decision with inspectable evidence. [Release results](RELEASE_RESULTS.md) |
| D-2 | Complete | [Technical documentation](TECHNICAL.md) records scope, data, flow and trade-offs. |
| D-3 | Complete | [Architecture diagrams](ARCHITECTURE_DIAGRAM.md) parsed in Workspace D. Final integration retained the diagram source. |
| D-4 | Complete | [AI log](../AI_LOG.md) records tools, ten consequential prompts, human decisions and the evidence behind AI corrections. |
| D-5 | Complete | [Reflection](REFLECTION.md) chooses evaluation uncertainty and records a scope trade-off and a proposed improvement. |
| D-6 | Rehearsal plans ready | [Five-minute walkthrough](../.plans/demo-runbook.md#five-minute-demo) and the reviewer-session runbook cover actual stored reports. The live reviewer session remains to be delivered. |
| S-1 | Repository and materials ready | The public README links to all reports and setup instructions. The [submission email](../.plans/submission-email.md) is prepared for delivery. |

The four new runs used the same evaluator and the authorized immutable
versions. The seven classifier gates and both FAQ outcomes are recorded with
their underlying observations. [Final release evidence](RELEASE_RESULTS.md)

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
