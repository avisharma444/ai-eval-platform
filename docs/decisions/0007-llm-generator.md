# 0007 — LLM answer generator for the demo RAG bot

**Status:** accepted (2026-11-27). Resolves Q-4 for the bot; test-case generation
and any LLM judge are not decided here.

**Context.** R-17 requires at least one LLM in Option A. The owner supplied an
OpenRouter API key with a $3 spending limit set on the key. The bot until now
answered with a deterministic extractive placeholder.

**Decision.**

1. **Provider: OpenRouter** (OpenAI-compatible chat API), called with `httpx`,
   which both packages already depend on. No vendor SDK.
2. **Model: `openai/gpt-4o-mini-2024-07-18`.** Chosen from OpenRouter's live
   catalogue on 2026-11-27 for pinnability, not quality. Among the cheap options it was
   the only one where all of these hold:
   - the request id is itself a dated snapshot, not a moving alias;
   - it is served by exactly one provider;
   - it accepts `temperature`, `seed` and a strict JSON schema.

   Rejected:

   | Candidate | Why not |
   |---|---|
   | `anthropic/claude-haiku-5.5` | Cheaper, but OpenRouter does not accept `temperature` for it. |
   | `openai/gpt-5.4-nano` | Same problem: no `temperature`. |
   | `deepseek/deepseek-v4-flash-0731` | Served by ~20 providers at fp4–fp32 quantisations, so the same id is not the same model. |
3. **Pins, all reported by `GET /health` and in every `/query` response:**
   - model snapshot;
   - `provider.order = ["openai"]` with `allow_fallbacks: false` and `require_parameters: true`;
   - temperature 0, seed 7, `max_tokens` 400;
   - strict JSON output schema `{answerable, answer, cited_chunk_ids}`;
   - versioned prompt (`rag-answer-v1`) and its SHA-256.

   Each response also records the model and provider that actually served it, the
   generation id and the reported cost.
4. **Refusal is the model's decision in LLM mode.** The coverage gate (refuse when
   the top chunk covers < 50% of the question's weighted terms) stays the default
   for the extractive baseline, which cannot judge whether text answers a question.
   In LLM mode it defaults to off (`RAG_MIN_COVERAGE=0`): the model sees the top-k
   excerpts and sets `answerable`. A question whose retrieval finds no text at all is
   still refused without calling the model.
   *Disclosed:* this default was chosen after the baseline showed the gate causing
   all five of its refusal errors. The questions that showed it are the same ones
   now used to score the LLM bot. There is no separate development set.
5. **Failure is an error, never a refusal.** Any of the following makes `/query`
   return HTTP 502:
   - a network or HTTP failure;
   - output that is not valid JSON or breaks the schema;
   - an "answerable" answer with no text;
   - output truncated at `max_tokens`.

   The evaluator records the 502 as `ERROR`. Reporting a failed call as a refusal
   would inflate refusal correctness.
   The mutation check injects exactly that bug and the suite catches it.
6. **The key** is read from `OPENROUTER_API_KEY`, sent only in the Authorization
   header, and tested never to appear in `/health`, `/query` or error messages. It
   is not stored in the repository. `make` reads a git-ignored `.env`
   (`.env.example` documents it). No attribution headers are sent to OpenRouter.

**Results (2026-11-27, same 45 draft questions, k = 5, two runs).**
Both runs gave identical verdicts and scores on all 180 results:

| | Extractive baseline | LLM bot, run 1 | LLM bot, run 2 |
|---|---|---|---|
| precision@5 | 0.518 | 0.518 | 0.518 |
| context recall | 0.971 | 0.971 | 0.971 |
| MRR | 1.000 | 1.000 | 1.000 |
| refusal correctness | 0.889 (5 over-refusals) | 1.000 (45/45) | 1.000 (45/45) |
| latency p50 / p95 | 3 / 15 ms | 1,879 / 2,416 ms | 1,794 / 2,689 ms |
| illustrative decision | CERTIFIED | NOT_CERTIFIED (p95 > 2,000 ms) | NOT_CERTIFIED (p95 > 2,000 ms) |
| generation cost | — | $0.0077 | $0.0076 |

- **Retrieval is unchanged** because it does not depend on the generator.
- **7 of the 45 answers were worded differently in the second run,** despite
  temperature 0 and a fixed seed. No current check scores the answer text, so no
  verdict changed. A future answer-quality check would be exposed to this
  (invariant 14).
- **Run cost:** the key reported $0.0132 spent after both runs plus three smoke
  queries.

**Consequences and open points.**
- **The decision is illustrative, not a certification.** The questions are an
  unreviewed draft (R-04), and the latency threshold is a placeholder: the release
  threshold is the owner's call (Q-6).
- **The refusal interval collapsed.** The core reported it as `[1.000, 1.000]`.
  A percentile bootstrap collapses when every case passes, so the run states more
  certainty than 45 cases support. A 45/45 Wilson interval is about [0.92, 1.00].
  This is a defect in the core's uncertainty reporting (R-16); see `TASKS.md`.
- **The test set is now written by one model family and answered by another.**
  The questions were authored by Claude; the answering model is GPT-4o-mini.
