# Test sets

## `rag-policy-v1.jsonl` — Option A questions over the Clef handbook (DRAFT)

45 questions over `data/corpus/clef-handbook` (pinned commit `a9a576eb`):

| Kind | Count | What it tests |
|------|-------|---------------|
| single-doc | 31 | Retrieval of the one document that holds the answer |
| multi-doc | 3 | Context recall when the answer spans two documents |
| unanswerable | 8 | Refusal when nothing in the corpus covers the topic |
| near-miss-unanswerable | 3 | Refusal when related text exists but does not answer the question |

**Provenance and status.** Written by Claude (Claude Opus 5.5, in Claude Code)
after reading the corpus; every unanswerable topic was checked absent from all
38 documents with `grep`. These are LLM-generated cases, so under R-04 and
`docs/decisions/0005-review-rules.md` they load as `GENERATED` / `UNREVIEWED` and
cannot be published until a person has approved every one.

**Case format** (defined by the RAG plugin, `backend/app/plugins/rag/schemas.py`):

```json
{"case_key": "q23",
 "input": {"question": "..."},
 "expected": {"answerable": true,
              "relevant_doc_ids": ["vacation-and-sick-leave", "working-remotely"],
              "reference_answer": "..."},
 "metadata": {"topic": "remote-work", "kind": "multi-doc"}}
```

Relevance is labelled per **document**, not per chunk, so the labels stay valid
if the bot's chunking changes. `reference_answer` is for human reviewers; no
check scores it.

**Known bias.** The author had read the documents, so questions tend to reuse
their wording, which flatters lexical (BM25) retrieval: the baseline bot scores
MRR 1.00. Reviewers should consider rewording some questions, and a paraphrased
variant of the set is a planned extension.
