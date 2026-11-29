# Conversation plugin v1

Register `ConversationPlugin` from `app.plugins.conversation` as `conversation`
and select connector `openai-chat`. Set `url` to the exact chat completions
endpoint and `model` to the model the target accepts. The optional `timeout_s`
defaults to 30 seconds per request. The core also applies its conversation-level
timeout. Configure the application's warm-up endpoint before collecting release
timing and verify the recorded warm-up succeeded.

The connector sends `model`, `messages` and `stream: true`. The simulated user
chooses one authored variant per turn using a local PRNG seeded from
`simulator_seed` (default 0) and the case ID. Each request includes the previous
visible assistant replies in order, including explicit refusal text. Observations
keep the content and refusal channels separately and record the last model
reported in each stream. A response needs a finish reason and `[DONE]`. A failed
or incomplete turn fails the entire conversation. With `auth_token_env`, supply
an `EVAL_TARGET_*` token reference and bind its companion `<NAME>_URL` to the
exact endpoint, including query parameters. Redirects are disabled.

Each case contains two to four turns. Labels declare scope per turn and one
or more groups of acceptable literal anchors per in-scope turn. Goal completion
passes when every in-scope turn answers and matches at least one anchor in each
group, using case folding and normalized whitespace. Refusal is detected via a
visible refusal delta or a case-authored marker at the start of the normalized
reply. Evidence identifies the affected turns with one-based indices. A refusal
signal can hide a substantive answer later in a mixed reply, and matching an
anchor alone establishes phrase coverage. Cases with absent labels and checks
with no applicable turns receive a reason and an unscored verdict. Invalid
labels produce errors.

Over-refusal and under-refusal score the fraction of applicable turns that
violate scope in each conversation. Their metric means weight conversations
equally. TTFT p50/p95 pool all observed turns and use 95% percentile bootstrap
intervals with whole conversations as the sampling unit. Per-check timing
evidence flags fewer than ten conversations as low confidence. The core
omits degenerate intervals from metric summaries and marks those metrics
low confidence. Core end-to-end latency remains a separate measure.

The local fixed-stream replay uses 24 synthetic cases and compares all 72
content check results. A fresh target completion and its timing can vary.
The release bounds are defined in `configs/policies/conversation-release-v1.yaml`.
