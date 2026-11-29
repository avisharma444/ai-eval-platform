# Research and reflection (D-5)

> **Draft for the owner.** It is written from the project record. Section 1 holds
> three candidate concepts; the brief asks for one, so keep one and delete the
> others. Edit the wording of sections 2 and 3 into your own.

## 1. A recent concept that influenced the approach

### Candidate A: error bars on evals

**The idea.** An eval score is an estimate from a sample of questions, so it should
be reported with its uncertainty. Miller,
[*Adding Error Bars to Evals*](https://arxiv.org/abs/2411.00640) (Anthropic, 2024),
argues for this: treat the questions as draws from a larger population, report a
standard error beside every score, and plan the eval's size with a power analysis.

**Where it shows here:**
- Every score carries a seeded 95% interval and a low-confidence flag.
- A release gate whose interval straddles its threshold is flagged borderline, not
  silently passed.
- Every metric shows its count of cases.

**Where it pushes further than we went:**
- **The paper prefers analytic standard errors to the bootstrap we used.** At the
  extremes, both an analytic standard error and our percentile bootstrap claim
  certainty: at 45/45, both give a zero-width interval. That was W-7. It is now
  fixed with a Wilson interval, which gives 0.921–1.0.
- **Power analysis would have told us** before the build that 45 questions cannot
  separate a refusal rate of 0.95 from one of 1.0.

### Candidate B: LLM judges are biased, so score in code where you can

**The idea.** Zheng et al.,
[*Judging LLM-as-a-Judge*](https://arxiv.org/abs/2306.05685) (NeurIPS 2023), found
that LLM judges agree with people about as often as people agree with each other.
They also documented position, verbosity and self-enhancement biases.
[Ragas](https://arxiv.org/abs/2309.15217) (Es et al., EACL 2024) defines RAG metrics
such as context precision and recall that an LLM computes, with no human-labelled
ground truth.

**Where it shows here.** We took the opposite trade:
- each question is labelled with the documents that hold its answer;
- precision@k, recall and MRR are arithmetic over those labels;
- refusal is a flag compared with a label.

The scores are reproducible, cost nothing per run, and explain themselves, as in
"retrieved 5 chunks from 'Working Remotely' and none from 'vacation-and-sick-leave'".
The price is that the answer text itself is never scored (section 2).

### Candidate C: LLM-written test sets need human review

**The idea.** Generating test cases with an LLM is now common: Ragas, for example,
ships a test-set generator. A generated case reads well and can still be wrong in
ways its author cannot see.

**Where it shows here:**
- **The rule.** Every case starts unreviewed, there is no "approve all", and
  publishing is refused until a person has reviewed each one.
- **The evidence.** The 45 questions were written by Claude Code, which had also
  checked that each answer was supported by a quoted line. The human review still
  found six expected answers that dropped a condition the handbook states (AI_LOG
  W-14), such as a limit that applies only in a program's first year. The AI's own
  check had passed all six.

## 2. One thing deliberately not built, and why

**A score for the answer itself:** correctness against the reference, or grounding in
the cited chunk.

- **Why not:**
  - **The brief's Option A metrics are retrieval and refusal,** and both can be
    computed in code.
  - **Scoring free text needs either an LLM judge or brittle string rules.** A judge
    would bring the biases above into the release decision, and it would have to be
    pinned, versioned and itself evaluated (R-18).
  - **The time went into making the scores that are required trustworthy instead:**
    - N/A is never 0, and an error is a failure;
    - the test set is frozen and reviewed;
    - The hardening mutation catalog contains 98 entries. Named tests catch
      97, and one triggers a collection/import error.
- **What it costs.**
  - **Case q23:** the bot told a user to give 7 days' notice before a vacation. It
    took that number from the remote-work passage. The vacation passage was never
    retrieved: it asks for a week's notice on the shared calendar.
  - **Right by coincidence.** The answer matches only because a week is 7 days, and
    it leaves out the calendar step.
  - **No metric sees the answer at all.** Recall fails for that case, but nothing
    scores whether the answer is grounded, and the release still certifies.
- **The next step** would be a grounding check in the RAG plugin, not the core: does
  each claim in the answer appear in the chunk it cites? It can be done in code for
  numbers and dates before any judge is needed.

## 3. One improvement given more time

**Gate hallucination on its own.**

- **The problem.** Refusal correctness pools two failure modes in one pass rate:
  - refusing an answerable question, which is a nuisance;
  - answering an unanswerable one, which is a likely hallucination.
- **Why that matters.** At the release gate of 0.95, 2 of the 45 cases may fail, so
  the bot could answer 2 of the 11 unanswerable questions and still be certified
  (ADR 0010).
- **The improvement.** Split it into two metrics in the RAG plugin, over-refusal and
  answered-unanswerable, and gate the second strictly. No core change is needed: the
  core already aggregates any pass rate with a Wilson interval.
- **The catch.** 11 unanswerable cases make a wide interval: 11/11 gives about
  0.74–1.0. So the honest version of this improvement also needs more unanswerable
  questions, which means another round of human review.

*(The improvement first drafted here, honest intervals at 100% (W-7), has since been
built: core 0.2.0.)*

*Status, 29 November 2026. The two refusal subgroups are now reported with
Wilson intervals on applicable cases. The release gate still uses the pooled
rate.*
