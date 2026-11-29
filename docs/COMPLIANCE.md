# Release candidate requirements status

Scope follows ADR 0004. The submission implements Option A and uses a minimal
classifier to demonstrate the plugin boundary. Recruiter confirmation of this
reading and the public corpus substitution is pending. See [open questions](OPEN_QUESTIONS.md).

Local evidence keys used below:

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
| R-B1 | Outside chosen scope | Full conversational option depends on recruiter clarification. |
| R-B2 | Outside chosen scope | No conversational connector. |
| R-B3 | Outside chosen scope | No simulated multi-turn user. |
| R-B4 | Outside chosen scope | No conversational metrics. |
| R-B5 | Outside chosen scope | No conversational test set. |
| R-C1 | Partial | Backend verifies a minimal HTTP classifier plugin. Two trained deployed models are outside the chosen scope. |
| R-C2 | Partial | Backend verifies AUC with a stratified bootstrap and accuracy with a Wilson interval. F1 is outside the chosen scope. |
| R-C3 | Outside chosen scope | Calibration is unimplemented. |
| R-C4 | Partial | Backend verifies selection-rate ratio with a declared group and N/A without one. Equal-opportunity gap is outside scope. |
| R-C5 | Outside chosen scope | PSI is unimplemented. |
| D-1 | Verified in production | The evaluator, target and dashboard deploy `be92682`. The single v2 demonstration certified. |
| D-2 | Complete locally | [Technical documentation](TECHNICAL.md) records scope, data, flow and trade-offs. |
| D-3 | Complete locally | [Architecture diagrams](ARCHITECTURE_DIAGRAM.md) parsed in Workspace D. Final integration retained the diagram source. |
| D-4 | Complete locally | [AI log](../AI_LOG.md) records tools, ten consequential prompts, human decisions and the evidence behind AI corrections. |
| D-5 | Complete locally | [Reflection](REFLECTION.md) chooses evaluation uncertainty and records a scope trade-off and a proposed improvement. |
| D-6 | Walkthrough verified | [Demo runbook](../.plans/demo-runbook.md) and a verified production walkthrough. The live reviewer session remains to be delivered. |
| S-1 | Reviewer access pending | README includes the live v2 certification, historical rejection, local control runs and setup instructions. The final written materials and release records are integrated locally. |

The remaining submission steps are publishing the final documentation,
confirming reviewer access, and delivering the reviewer session. If the recruiter
requires the full Options B and C or the supplied corpus, the corresponding
rows above describe the remaining scope gap.
