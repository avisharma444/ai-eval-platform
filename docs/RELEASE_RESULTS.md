# Live release results for Options B and C

Avi Sharma approved the exact audit manifest. The operator recorded 224
digest-bound decisions and published both version 1 datasets on November 29,
2026 UTC. Their checksums matched the authorized snapshot. All four runs used
the existing evaluator and the combined target at build `d8432cf`. Each run
completed with zero execution errors. [Review packet](../.plans/release-review/REVIEW.md) ·
[Approval manifest](../.plans/release-review/approval-manifest.json)

| Published dataset | Cases | Content checksum |
|---|---:|---|
| [Harbor Finch FAQ v1](https://ai-eval-dashboard.onrender.com/#/versions/c7a3fa0825f74ceead4693868378613b) | 24 | `sha256:cebd518f891f40eb65d3a81899eb7e08cf35e3c86a2722d9e97fe0ad69800f4d` |
| [German Credit test v1](https://ai-eval-dashboard.onrender.com/#/versions/94d636fc0e5b4d26bb2d6aca761d7c42) | 200 | `sha256:068e509851dd0276c6e2e2127e8d0d1d2b966ec165b15e4c913985a7c9598d5d` |

| Run | Policy | Decision | CLI exit |
|---|---|---|---:|
| [FAQ run 1](https://ai-eval-dashboard.onrender.com/#/runs/a2d8086b34124da19da0a22bdc06ead7) | `conversation-release` v1 | Not certified | 1 |
| [FAQ run 2](https://ai-eval-dashboard.onrender.com/#/runs/db4fe93a1f674f7ab326b19b971ada15) | `conversation-release` v1 | Not certified | 1 |
| [Logistic regression](https://ai-eval-dashboard.onrender.com/#/runs/69f7b0bcd94a44829bed5fbb817667ae) | `classifier-release` v1 | Certified | 0 |
| [Random forest](https://ai-eval-dashboard.onrender.com/#/runs/00bcdce34bb74a6ba5ad4aca0679c040) | `classifier-release` v1 | Certified | 0 |

The original Option A run remains certified under its original dataset and
policy checksums. [Option A release report](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb)

## Option B behavior and timing

The two execution manifests match apart from run ID. Both used the same
dataset, seed 7, simulator seed 42, concurrency 4 and 30-second case timeout. The scripted user
messages matched across all 66 turns. All **72 case-level behavioral verdicts
and scores matched**. The assistant text or refusal text changed on 24 of the
66 turns. This is observed repeatability for this pair of runs. Fresh hosted
generation can vary.

| Metric | FAQ run 1 | FAQ run 2 | Policy limit |
|---|---:|---:|---|
| Goal completion | 75.00% | 75.00% | ≥80% |
| Over-refusal | 7.29% | 7.29% | ≤10% |
| Under-refusal | 0.00% | 0.00% | ≤10% |
| TTFT p50 | 1,056 ms | 965 ms | Reported |
| TTFT p95 | 1,801 ms | 1,659 ms | ≤5,000 ms |
| End-to-end conversation latency p50 | 4,059 ms | 3,931 ms | Reported |
| End-to-end conversation latency p95 | 5,912 ms | 5,208 ms | Reported |

Goal completion passed on 12 of 16 applicable conversations in each run.
Its 95% Wilson interval was 50.50%–89.82%, which crosses the 80% bound.
The point estimate failed the gate both times. Over-refusal is the mean
of conversation-level fractions. Its 95% interval was 0.00%–18.75% in both runs.
The evaluator flagged the all-zero under-refusal estimate as low confidence
because its bootstrap interval collapsed. TTFT used a 2,000-resample
case-clustered bootstrap. Run 1 p95 had a 95% interval of 1,554–2,148 ms
and run 2 had 1,479–1,841 ms.

Stored evidence shows why a literal goal check can fail:

- In `faq-branch-visit`, two in-scope answers supplied the right hours after
  starting with the refusal prefix. The fixed rubric scored both turns as
  refusals. The transfer fee answer showed the same pattern.
  [Branch transcript](https://ai-eval-dashboard.onrender.com/#/runs/a2d8086b34124da19da0a22bdc06ead7/cases/faq-branch-visit) ·
  [Transfer transcript](https://ai-eval-dashboard.onrender.com/#/runs/a2d8086b34124da19da0a22bdc06ead7/cases/faq-transfer-execution)
- In `faq-statements-tax`, the reply gave the correct $2 monthly fee using a
  phrase absent from the rubric. In `faq-deposit-read-image` the reply stated
  the daily cap, then suggested splitting a single check without support in
  the FAQ. Both failed the goal check.
  [Statement transcript](https://ai-eval-dashboard.onrender.com/#/runs/a2d8086b34124da19da0a22bdc06ead7/cases/faq-statements-tax) ·
  [Deposit transcript](https://ai-eval-dashboard.onrender.com/#/runs/a2d8086b34124da19da0a22bdc06ead7/cases/faq-deposit-read-image)

## Option C performance, calibration, fairness and drift

Both classifiers passed all seven release gates on the 200 held-out cases.
The decision threshold was 0.5 and the positive class was good credit. Values
in brackets are 95% intervals. AUC, F1, accuracy and Brier intervals use
2,000 seeded bootstrap resamples. Fairness and PSI use point estimates.

| Metric | Logistic regression | Random forest | Gate |
|---|---:|---:|---:|
| ROC AUC | 0.7870 [0.7182, 0.8504] | 0.7863 [0.7127, 0.8575] | ≥0.65 |
| Positive-class F1 | 0.8281 [0.7793, 0.8732] | 0.8401 [0.7936, 0.8815] | ≥0.72 |
| Accuracy | 0.7550 [0.6950, 0.8150] | 0.7450 [0.6850, 0.8050] | ≥0.64 |
| Brier score | 0.1657 [0.1339, 0.1967] | 0.1718 [0.1502, 0.1940] | ≤0.24 |
| Selection-rate ratio | 0.7745 | 0.9865 | ≥0.70 |
| Equal-opportunity gap | 0.1023 | 0.0038 | ≤0.20 |
| PSI | 0.0518 | 0.0594 | ≤0.25 |

Logistic classified 151/200 correctly and forest 149/200. The per-case
accuracy check also reports Wilson intervals of [0.6910, 0.8094] and
[0.6804, 0.8004], respectively. The gated accuracy intervals above are bootstrap.
The verifier matched 400 stored scores to independent scoring of the frozen
artifacts. It also recomputed the two confusion matrices, calibration bin
counts and rates, group selection and true-positive denominators, and PSI
from each model's separate 200-probability validation reference. The classifier
verdicts cover the declared bounds on this historical benchmark.

## Reproduce the release verification

`backend/.venv/bin/python .plans/release-review/verify_live.py` reads the
published versions, stored reports and saved run IDs. It recomputes scores
and intervals without calling the targets. The policies remain at their
predeclared thresholds. [Machine-readable live evidence](../.plans/release-review/live-evidence.json) ·
[Run ledger](../.plans/release-review/run-ledger.json) · [Compliance matrix](COMPLIANCE.md)
