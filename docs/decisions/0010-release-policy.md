# 0010 — The RAG bot's release policy

**Status:** accepted (2026-11-28). The thresholds are the owner's decision (Q-6).
Claude proposed values from the measured runs, and the owner chose each one.

**Context.**
- **The old policy was a placeholder.** Every run so far was judged by
  `rag-illustrative` v0, which was never meant as the release thresholds.
- **Its latency limit could not be met.** It required p95 ≤ 2,000 ms. The LLM bot
  measured about 3.1–3.6 s on Render's free plan, so no run could be certified.
- **What the deployed bot measured.** Two real runs on the reviewed set
  (`rag-policy-v1` v1, 45 cases), `667702c8` and `60a10216`, with 95% bootstrap
  intervals:

  | Metric | Measured (95% interval) | Old gate |
  |---|---|---|
  | precision@5 | 0.524 (0.453–0.600) | ≥ 0.3 |
  | context recall | 0.985 (0.956–1.0) | ≥ 0.8 |
  | MRR | 0.971 (0.926–1.0) | ≥ 0.7 |
  | refusal correctness | 45/45 (1.0–1.0) | ≥ 0.85 |
  | p95 latency | 3,143 ms and 3,628 ms (no interval) | ≤ 2,000 ms |

**Original decision.** `rag-release` version 1, now archived as
`configs/policies/superseded/rag-release-v1.yaml`, checksum
`sha256:ebd7156cffa1dccc05f6fb62e5d4e1339de3f4c7c2cc48c7ae35d9fd73785d1f`.

| Gate | New | Why |
|---|---|---|
| precision@5 | ≥ 0.4 | Below the interval's lower end (0.453) |
| context recall | ≥ 0.9 | Below the lower end (0.956) |
| MRR | ≥ 0.85 | Below the lower end (0.926) |
| refusal correctness | ≥ 0.95 | Allows 2 misses in 45; the old 0.85 allowed 6 |
| p95 latency | ≤ 5,000 ms | About 1.4 s above the slower run |
| error rate | 0 | Unchanged: any errored call fails the release |

- **Gate placement.** Each retrieval gate sits below the lower end of the bot's
  measured interval. A run fails when an aggregate document-label retrieval measure
  falls below its configured minimum. The old minimums caught only a collapse.
- **The old policy moves aside.** `rag-illustrative` goes to
  `configs/policies/superseded/`, which the service does not load. The dashboard and
  the CLI can then only offer the release policy.
  - **Earlier runs keep their decisions.** Each run stores a copy of its policy, so
    their decisions do not change.
  - **The local script still uses it.** `scripts/run_rag_eval.py` loads its
    illustrative thresholds. To compare scores, check the metric versions as well
    as the policy checksum.
  - **Its checksum stays pinned** (`770e4868…`).
- **Tests** (`tests/integration/test_policies.py`):
  - the service offers only `rag-release`;
  - its values and checksum are pinned;
  - it certifies the metrics of deployed run `60a10216`, saved as a fixture, with no
    gate borderline;
  - the same metrics fail under `rag-illustrative`;
  - a run just past any one threshold fails, naming that gate;
  - refusal allows 2 misses but not 3;
  - one errored call fails the release.

**Consequences and limits.**
- **These thresholds are fitted to today's bot.** They come from two runs of this
  bot on this set and on free hosting, not from a product requirement. The latency
  limit is the owner's judgement of what users tolerate there.
- **Refusal still pools two failure modes.**
  - The metric combines 34 answerable cases, where the expected behavior is to
    answer, with 11 unanswerable ones (8 off-topic, 3 near-miss), where the expected
    behavior is to refuse.
  - A target can answer 2 of the 11 unanswerable questions and meet the pooled 0.95
    gate with 43/45 overall and 9/11 in the unanswerable group.
- **Latency has no interval.** A p95 from 45 calls carries no interval, so the
  latency gate is flagged borderline only if p95 lands exactly on the limit (core
  0.2.0). The two runs differed by 485 ms.
- **Refusal could not be flagged borderline either, until core 0.2.0.** At 45/45 the
  bootstrap gave 1.0–1.0 (W-7). The Wilson interval now gives 0.921–1.0, so the 0.95
  refusal gate is flagged borderline. The run is still certified: the flag warns, it
  does not fail.
- **One error fails a run.** A single 502 from a sleeping bot fails the release. The
  client-side wake-up (W-16) exists for that.

**The certified run (2026-11-28).**
- **Run:** `dc34a04b41244332a42cdb8f71e2ccc6` on the deployed service, started with
  `ai-eval run --policy rag-release` after the push.
- **Result:** certified, exit 0, with no gate borderline. Policy checksum
  `sha256:ebd7156c…`, the pinned one.
- **Metrics:** precision@5 0.524, recall 0.985, MRR 0.971, refusal 45/45, p50
  2,297 ms, p95 3,336 ms.
- **The latency spread so far.** Three runs of this bot measured p95 at 3,143, 3,336
  and 3,628 ms. The limit is 5,000 ms.
- **The CLI's wake-up answered at once:** HTTP 200, so the bot was already awake. A
  cold start through the CLI has still not been observed (W-16).

**Certified again under core 0.2.0 (2026-11-29).**
- **Run:** `494a64248c5b43db9866cc42e75431c1`.
- **Result:** certified, exit 0.
- **What changed:** refusal 45/45 now reports 0.921–1.000, the Wilson interval, so the
  0.95 gate is flagged borderline (W-7 fixed). The release policy itself did not
  change.
- **Latency:** p95 2,732 ms, so four runs have measured 2,732–3,628 ms.

## Release policy v2

The service loads `configs/policies/rag-release-v2.yaml` with the same thresholds
and zero-error tolerance as v1. Its checksum includes the scope text. The scope applies
to the dataset and evaluator settings recorded with each run. The API report and CLI show the
scope saved with the run. Stored v0 and v1 policies retain their original checksums,
and the stored metrics can be used to replay their decisions.

The decision covers configured document-label retrieval, pooled refusal
correctness, response validation through the zero-error gate, and warm-call
p95 latency. Semantic answer correctness, hallucination-free generation and
complete passage-level grounding are outside the measured scope (ADR 0006). RAG connector and precision v1.1.0
respectively reject invalid responses and give repeated IDs only one slot of
precision credit. The run manifest records the scoring version.

Two additional pass rates expose refusal behavior on each group when selected.
`refusal_on_answerable` measures non-refusals among answerable cases.
`refusal_on_unanswerable` measures refusals among unanswerable cases. Each returns
N/A for the other group on a valid observation. Both report Wilson intervals and
are ungated. For an invalid response, the core records an error for every selected
check. The pooled refusal gate remains at 0.95.
