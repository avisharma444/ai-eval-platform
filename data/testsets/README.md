# Test sets

## `rag-policy-v1.jsonl` — Option A questions over the Clef handbook (REVIEWED, PUBLISHED)

45 questions over `data/corpus/clef-handbook` (pinned commit `a9a576eb`):

| Kind | Count | What it tests |
|------|-------|---------------|
| single-doc | 33 | Retrieval of the one document that holds the answer |
| multi-doc | 1 | Context recall when the answer spans two documents |
| unanswerable | 8 | Refusal when nothing in the corpus covers the topic |
| near-miss-unanswerable | 3 | Refusal when related text exists but does not answer the question |

**Provenance and status.** Written by Claude (Claude Opus 5.5, in Claude Code)
after reading the corpus; every unanswerable topic was checked absent from all
38 documents with `grep`. These are LLM-generated cases, so under R-04 and
`docs/decisions/0005-review-rules.md` they load as `GENERATED` / `UNREVIEWED` and
cannot be published until a person has approved every one.

**Human review (2026-11-28).** Avi Sharma reviewed all 45 in a Claude Code chat:
- **39 were approved as written.**
- **Six had their expected answer or labels corrected before approval**, because
  the answers dropped conditions the handbook states (AI_LOG W-14):
  - q09: "usually", and the announcement of weekend holidays;
  - q19, q20: the $2,000 limit and the two-event limit apply to the program's first
    year of implementation and to people joining after May;
  - q24: narrowed to the salary rubric for the first 10 employees;
  - q25: now answered by `guide-to-your-equity` alone;
  - q27: narrowed to the complaint policy, labelled `complaint-policy` only.
- **This file is exactly the published version 1** in the deployed service. The
  published checksum `sha256:21cd360ef3b076d45c5124fc945fcd975d7f6a01b22da5582abbb9b9c78e0a61` equals the checksum computed from this file.
  Changing it now means a new version.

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

## Additional benchmark test sets

- `conversation-faq-v1.jsonl` contains 24 generated multi-turn conversations
  over a synthetic FAQ. The versioned written scope and the target configuration
  are in the [assistant target](../../applications/assistant_demo/README.md).
- `german-credit-test-v1.jsonl` contains the 200 held-out public German Credit
  records. The [classifier target](../../applications/credit_demo/README.md)
  documents UCI provenance, preprocessing, the train/validation/test split,
  artifacts and the declared age-group attribute.

Both imports start unreviewed. Their dashboard versions show the actual review
and publication status.
