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
2. **The test set labels relevant documents.** Checks match a chunk's declared
   `doc_id` against the case's `relevant_doc_ids`. The labels survive changes to
   chunking. A passage from a labelled document can match even when it gives
   no evidence for the answer.
3. **Three document-label measures use the first k returned slots.**

   | Check ID | Estimand |
   |---|---|
   | `context_precision_at_k` | Document-label precision among returned chunks. In v1.1.0 the first slot for each chunk ID earns credit if its document matches. Divide the credited slots by the returned slots, at most k. |
   | `context_recall` | Document recall at k. Divide the distinct labelled documents found by the distinct documents labelled for the case. |
   | `mrr` | MRR at k by document label. Take the reciprocal of the first matching slot's rank, or zero if none matches. The aggregate is the mean of the case scores. |

   For an answerable question, zero returned slots score zero on all three
   measures. One matching slot returned alone gives precision and reciprocal
   rank of 1.0. Recall can still fall below 1.0 if a labelled document is
   missing. For k or more returns, only the first k are scored. With k = 5,
   one match and four noisy slots give precision 0.2. All three measures are
   N/A for unanswerable questions.

   The first occurrence of a chunk ID retains its rank. Later repeats take up
   slots and earn zero additional precision credit. Five copies of one matching
   chunk therefore give precision 0.2 under v1.1.0. Precision v1.0.0 credited
   matching slots independently. Document recall and reciprocal rank keep
   their definitions. Precision evidence records the original slot ranks and
   repeat count. The observation retains the full returned list. The connector
   rejects conflicting text for a repeated ID anywhere in the response.

   **Passage support is outside the release gates.** The audit's q01 payroll
   passage matches the vacation document label but omits the vacation
   entitlement. q23 can retrieve one wrong passage from each labelled document
   and still get full document recall. The local controls demonstrate that
   such a target can certify. Refusal checks measure answering or refusing
   based on answerability, and the reference answer is available for human review.
4. *(For the extractive baseline; in LLM mode the model decides, see ADR 0007.)*
   **Refusal is decided before generation** by an IDF-weighted coverage rule
   (refuse if the best chunk covers < 50% of the question's weighted terms),
   fixed before any evaluation was run, not tuned on the test set.
5. *(Superseded by ADR 0007: the LLM generator is now available; the extractive one
   is kept as the no-LLM baseline.)* **The generator is a deterministic extractive placeholder, not an LLM.** The
   brief requires an LLM for Option A (R-17); it plugs in behind the same
   `/query` contract once a provider and pinned model are chosen (Q-4). No
   retrieval score uses answer text. A blank answer is valid only with a literal
   JSON `"refused": true` flag.

**Known bias.** The 45 questions were written by an LLM that had read the
documents, so they reuse the documents' wording; lexical BM25 retrieval benefits
(baseline MRR 1.00). Paraphrased questions are the obvious next probe and a
natural first research extension (metamorphic testing).
