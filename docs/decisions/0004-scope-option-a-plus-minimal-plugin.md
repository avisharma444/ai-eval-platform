# 0004 — Scope: Option A in full, plus a minimal second plugin

**Status:** accepted (decided by the developer, 2026-11-27)

**Context.** The brief is ambiguous (Q-1): a section heading says "Evaluate All 3
Application in Depth", while the mandatory deliverable D-1 says "the core, plus one
option". Building all three in depth in 72 hours would leave each one shallow.

**Decision.**

1. **Option A (RAG chatbot) in full:** the RAG bot, its connector, precision@k,
   recall, MRR and refusal checks, ≥30 reviewed questions with ≥8 unanswerable,
   one certified and one not-certified run.
2. **A minimal second plugin from Option C (classifier)** whose only job is to
   prove R-02: added with no change to `app/core`. Scope: one connector for a
   JSON prediction endpoint, a run-level AUC check with a bootstrap interval, and
   a run-level fairness check that returns NOT_APPLICABLE when no sensitive
   attribute is declared. No model training beyond a small fixture model, and no
   calibration or PSI.

**Why Option C for the second plugin, not B.** Option C is the opposite shape to
RAG: metrics need the whole run (AUC, fairness), payloads are numeric, and no LLM
is involved. If the core were quietly shaped around question-and-answer cases,
this plugin would expose it. A slice of Option B (text in, text out) would look
too much like RAG to prove much.

**Consequences.** The README and technical document must say plainly that only
Option A is complete and the classifier plugin is an extensibility proof, not an
Option C implementation.

**Implemented (2026-11-28).** `backend/app/plugins/classifier`, in a commit that
changes nothing under `backend/app/core`. Beyond the scope above:
- **`accuracy`, a per-case check.** It shows the plugin uses both check scopes.
- **`selection_rate_ratio`** is the fairness check. Its config names the sensitive
  attribute.
- **Every check's config is validated,** so a misspelt key is an ERROR.
- **A failed call makes the run-level checks ERROR,** whatever the policy's
  `max_error_rate`: one result per run check means one failure is 100% of it.

Not deployed with a target or a policy; tested end to end in process. See
`ARCHITECTURE.md`.
