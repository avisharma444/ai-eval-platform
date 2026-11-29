# Evaluation service demo rehearsal

## Before the demo

1. Run the local frontend tests and build. Use a disposable database and public
   fixture data for any writes during rehearsal. In the dashboard, choose an
   application on **Runs**, open **Create test set**, and enter cases as a JSON
   array of `case_key`, `input`, optional `expected` and optional `metadata`.
   Review the full content and digest in the draft, publish, and start a run.
2. For the owner-approved deployed walkthrough, open the evaluator and bot
   `/health` pages a few minutes early. Compare their build revisions with the
   release commit. Confirm reviewer access and open the dashboard. Use the
   [stored live v2 report](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb).

## Walkthrough

1. On **Runs**, open the certified report for `3c4f3729` (click one). Call out
   `rag-release` v2, `rag-policy-v1` v1, core 0.3.0 and the two recorded build
   revisions. Show the frozen scope covering configured retrieval, pooled
   refusal, response validation through the zero-error gate, and warm-call p95.
2. Open **q23 → evidence** (click two). The case labels the vacation and remote
   work documents. The bot retrieved five chunks from *Working Remotely* and
   missed *Vacation and Sick Leave*. Open the raw observation to show the exact
   answer and ranked payload. Document-label precision is 1.0 and MRR is 1.0,
   while document recall is 0.5. Over 34 answerable cases, recall is
   `(33 + 0.5) / 34 ≈ 0.9853`. The 0.9 gate passes. The vacation passage and
   semantic correctness are outside the gate.
3. Return to the report and explain the refusal confidence interval. With every
   case passing, the 95% Wilson lower bound reduces to `n / (n + 1.96²)`.
   For 45/45 this is `45 / 48.8416 ≈ 0.921`, and for 11/11 it is
   `11 / 14.8416 ≈ 0.741`. The pooled 1.0 meets 0.95 and is borderline because
   its interval crosses the threshold. The subgroup rates are ungated. Open the
   [u01 case](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb/cases/u01)
   to show the actual refusal and the three unscored retrieval results.
4. Show the stale-review regression in the local frontend. After loading a
   draft, apply a synthetic edit between display and approval. The API returns
   409, the reviewer sees both revisions and sends a fresh approval for the
   current digest. The audit's baseline probe observed HTTP 200 on the stale
   decision. The fixed probe expects 409.

   ```sh
   npm --prefix frontend test -- -t 'a stale review is refused'
   backend/.venv/bin/python -W ignore .plans/audit/repro/review.py --expect fixed --revision-field content_sha256
   ```

5. Run the local same-policy examples. The label-based oracle certifies under
   v2. The always-answering target fails pooled refusal under the same policy.
   The two-missed-refusals example shows how the subgroup discloses 9/11 while
   43/45 pooled still passes.

   ```sh
   (cd backend && .venv/bin/python -m pytest -q tests/integration/test_release_policy_examples.py)
   ```

6. For the live code change, demonstrate registering a small ungated check
   through a plugin. Explain how the same report shows generic run-level check
   evidence, such as an AUC check and its stored observation reference. Keep
   editor changes in a scratch branch and use local target responses.
7. Review the limits. The assignment implementation focuses on Option A and
   uses a minimal classifier for the integration example. The gates measure
   document-level relevance, refusal behavior, successful-call latency and
   errors. A hosted model can produce different answers on fresh calls.
   Review identity is self-declared by an authorized operator. For further
   scope and operational limits, see [the technical documentation](../docs/TECHNICAL.md).

## Options B and C in the 45-minute reviewer session

After the existing Option A walkthrough, show the live plugin and policy
catalogues, then the shared report routes. The B and C targets share a
[health endpoint](https://ai-eval-pattern-targets.onrender.com/health) with
the prompt and both artifact revisions.

- **Option B.** Open the conversation test set and show the in-scope and
  out-of-scope expectations. For a published version, open a completed run and
  follow a failing check to the corresponding transcript. Explain how the
  seeded wording and real assistant history feed each request. Compare the two
  runs' content verdicts and inspect TTFT separately. If the draft is still
  pending review, show the blocking state and the fixed-stream control test.
- **Option C.** Show the two independently fitted models and the fixed split.
  For a published version, compare the two reports under the same policy and
  show a probability, true label and model revision on a case page. Open
  reliability bins and fairness group denominators in run-level evidence.
  Compare PSI against each model's validation scores. If review is pending,
  show both live prediction endpoints and the local metric tests.
- **Live code change.** Use a disposable test fixture to change a scoped
  conversation expectation or classifier gate, then show the changed verdict.
  A versioned production policy and the existing Option A evidence remain
  available for the reviewer to inspect.

[Requirement verification and review links](../docs/COMPLIANCE.md)
