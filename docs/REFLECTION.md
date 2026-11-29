# Research and reflection (D-5)

## 1. Report uncertainty alongside eval scores

Evan Miller's 2024 paper treats eval questions as a sample from a larger set of
possible questions and argues for reporting uncertainty alongside the score.
That principle guided how we revised the release report. Our first
implementation bootstrapped per-case scores and pass rates, so a live
45/45 on pooled refusal correctness produced a point interval of
`[1.000, 1.000]`. I approved switching pass rates to Wilson intervals. The
historical live run `494a6424` still passed the 0.95 refusal gate, but its 95%
interval of `[0.921, 1.000]` made the gate borderline. The core uses a seeded
bootstrap for mean scores and flags degenerate intervals as low confidence.
These intervals describe uncertainty under the metric's sampling assumptions.
Our 45 hand-curated questions give limited evidence about future questions.
[Adding Error Bars to Evals](https://arxiv.org/abs/2411.00640) ·
[AI log, W-7 and P-12](../AI_LOG.md) · [Historical live runs](../README.md)

AI accelerated the first implementation, test scaffolding and benchmark
drafting. During review, I asked for six benchmark corrections, including the
scope of the first-year learning budget and a case that required two document
labels when either would have answered the original question. Claude's source
check had passed the draft. Later, Codex reproduced a stale approval of edited
content and a PostgreSQL publication race despite the earlier green suite. I
chose to bind reviews to the displayed content digest and serialize draft
changes with publication. The audit also found that a plugin could mutate
nested evidence after hashing. The repair gives each check its own copy and
preserves the canonical observation. With fixed observations, deterministic
checks and the same seed, the scores are replayable. Fresh hosted model calls
and latency can still vary. [Benchmark review](../AI_LOG.md) ·
[Independent audit](../.plans/audit/AUDIT.md) ·
[Core evidence and provenance](decisions/0012-evidence-isolation-and-provenance.md)

## 2. Leave semantic answer scoring out of the release gate

I kept the RAG plugin focused on the brief's retrieval and refusal metrics.
Document labels gave me deterministic scores and failure reasons within 72
hours. A free-text correctness gate would have needed a scoring rubric and
validation beyond the reference answers. On q23 the live bot retrieved five
remote-work chunks and missed the vacation policy. Document recall caught the
missing source, while the aggregate still certified. The bot borrowed the
seven-day notice from the remote-work passage and omitted the vacation
calendar step. Precision uses the returned slots up to k, and retrieval is
N/A for unanswerable cases. The scores leave passage support and semantic
correctness unmeasured. The dataset uses 38 public CC0 Clef
handbook documents as a substitute for the assignment corpus. Recruiter
confirmation is unrecorded. [Corpus and relevance](decisions/0006-option-a-corpus-and-relevance.md) ·
[q23 evidence](TECHNICAL.md)

## 3. Gate refusal on unanswerable questions separately

I kept the subgroup rates diagnostic in v2. A local controlled run illustrates
why I would revisit that decision. Two missed refusals can leave the pooled
score at 43/45, above the 0.95 gate, while only 9 of 11 unanswerable questions
are refused. Even 11/11 gives a 95% Wilson lower bound of about 0.74. I would
choose an evidence target before collecting cases, add and review a held-out
set of near misses and other unanswerable questions, then use a versioned
policy to gate the existing unanswerable-only metric. The RAG plugin already
emits that rate, and the core can apply the new gate through configuration.
[Release policy](decisions/0010-release-policy.md) ·
[Local controlled examples](../backend/tests/integration/test_release_policy_examples.py)
