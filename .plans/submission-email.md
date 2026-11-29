# StatusNeo submission email draft

**Subject** — FDE assignment submission | AI Evaluation Platform

Hi StatusNeo team,

I’m submitting my AI Evaluation Platform assignment. The deployed evaluator
runs all three required application patterns through the same reviewed dataset,
certification and evidence workflow. [GitHub repository](https://github.com/avisharma444/ai-eval-platform) ·
[Live dashboard](https://ai-eval-dashboard.onrender.com) ·
[API documentation](https://ai-eval-api-y9jf.onrender.com/docs)

- **Option A** — The Clef handbook RAG chatbot certified on 45 reviewed
  questions. The report links directly to retrieval and refusal evidence.
  [RAG report](https://ai-eval-dashboard.onrender.com/#/runs/3c4f37297a1e4da2a7c72473d057ecdb)
- **Option B** — The Harbor Finch FAQ assistant completed both live
  evaluations of 24 published conversations. Both returned a negative
  certification because goal completion was 75% against an 80% gate.
  All 72 behavioral verdicts and scores matched across the pair.
  [First FAQ report](https://ai-eval-dashboard.onrender.com/#/runs/a2d8086b34124da19da0a22bdc06ead7) ·
  [Second FAQ report](https://ai-eval-dashboard.onrender.com/#/runs/db4fe93a1f674f7ab326b19b971ada15)
- **Option C** — Logistic regression and random forest both certified on the
  same 200 held-out German Credit cases. The reports include bootstrap
  intervals, calibration, fairness and PSI. [Logistic regression report](https://ai-eval-dashboard.onrender.com/#/runs/69f7b0bcd94a44829bed5fbb817667ae) ·
  [Random forest report](https://ai-eval-dashboard.onrender.com/#/runs/00bcdce34bb74a6ba5ad4aca0679c040)

The repository includes setup instructions, the architecture diagram, the
AI usage log, and a verification script for the stored results. I’m available
for the live walkthrough and edge-case discussion.
[README](https://github.com/avisharma444/ai-eval-platform#readme) ·
[Release results and limitations](https://github.com/avisharma444/ai-eval-platform/blob/main/docs/RELEASE_RESULTS.md)

Best,

Avi Sharma
