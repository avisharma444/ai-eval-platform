# 0006 — Option A corpus, relevance labels and the placeholder generator

**Status:** accepted

**Context.** The brief promised ~40 synthetic company-policy documents; the
reviewers will not supply them (Q-2). The brief allows public or synthetic data.

**Decision.**

1. **Corpus: the Clef employee handbook** (github.com/clef/handbook, CC0-1.0,
   pinned at commit `a9a576eb`). It is a real company's published handbook:
   38 Markdown documents on leave, benefits, pay and equity, conduct, privacy,
   remote work, hiring and operations. `README.md` (an index linking every page)
   is excluded because it would match almost any query. Files are copied
   byte-for-byte; `manifest.json` records each SHA-256, and the bot refuses to
   start if any document has changed.
   *Rejected:* generating 40 synthetic documents (internally inconsistent unless
   done carefully, and less convincing than real policy text); Bixal's techbook
   (no licence file); mixing two handbooks (conflicting policies would make
   "relevant" ambiguous).
2. **Relevance is labelled per document**, not per chunk. A retrieved chunk is
   relevant when its `doc_id` is in the case's `relevant_doc_ids`. Labels stay
   valid if the bot's chunking changes; the cost is that a long document's
   irrelevant section counts as relevant.
3. **Precision@k divides by the chunks actually returned (at most k).** With
   small documents and k = 5, perfect retrieval of a one-chunk document scores
   0.2. That is correct (the other four chunks are noise in the model's context),
   so the release threshold must be set with it in mind.
4. *(For the extractive baseline; in LLM mode the model decides, see ADR 0007.)*
   **Refusal is decided before generation** by an IDF-weighted coverage rule
   (refuse if the best chunk covers < 50% of the question's weighted terms),
   fixed before any evaluation was run, not tuned on the test set.
5. *(Superseded by ADR 0007: the LLM generator is now available; the extractive one
   is kept as the no-LLM baseline.)* **The generator is a deterministic extractive placeholder, not an LLM.** The
   brief requires an LLM for Option A (R-17); it plugs in behind the same
   `/query` contract once a provider and pinned model are chosen (Q-4). No
   evaluation score depends on the generator except refusal, which the bot
   currently decides from retrieval.

**Known bias.** The 45 questions were written by an LLM that had read the
documents, so they reuse the documents' wording; lexical BM25 retrieval benefits
(baseline MRR 1.00). Paraphrased questions are the obvious next probe and a
natural first research extension (metamorphic testing).
