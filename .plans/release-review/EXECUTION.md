# Approval and live evaluation commands

The exact approval has been recorded and the four submissions are complete.
Use the saved [run ledger](run-ledger.json) and the [verification command](../../docs/RELEASE_RESULTS.md#reproduce-the-release-verification)
to reproduce the evidence through public reads.

The operator records the human decision for the exact [approval manifest](approval-manifest.json).
CD into the repository root for the commands below. The read-only command checks
all 224 content digests, both draft identities, the live application configs and
the active policy checksums.

```bash
backend/.venv/bin/python .plans/release-review/execute.py \
  .plans/release-review/approval-manifest.json --verify
```

After the human explicitly approves the fingerprint, run this command with the
reviewer name from that approval. The operator key is read from Keychain and
sent only to the evaluator.

```bash
EVAL_API_KEY="$(security find-generic-password -s ai-eval-platform-api-key -w)" \
  backend/.venv/bin/python .plans/release-review/execute.py \
  .plans/release-review/approval-manifest.json \
  --approval sha256:9fc9c62e28c5728c8748dfe4de193a490b109bfe7e41d9b6cac8eeff3b136809 \
  --reviewer '<name from explicit human approval>'
```

The command sends the following calls, in order, to
`https://ai-eval-api-y9jf.onrender.com`.

1. `POST /cases/{id}/review` for each manifest case with the human reviewer’s
   name, `decision: "APPROVED"`, that case’s `content_sha256`, and the manifest
   fingerprint in the note.
2. After checking every recorded review and digest,
   `POST /versions/{version_id}/publish` with the same name under `publisher`.
   Check both published checksums against the manifest before starting runs.
3. Request the target’s public health endpoint without a key. Submit four
   `POST /runs` bodies as shown below. Both conversation bodies are identical,
   including the fixed seed, timeout and concurrency.

| Run | `application_id` | `dataset_version_id` | `policy` |
|---|---|---|---|
| Conversation 1 | `73f9f43aca3d4a2baa8d249b3e1e39e8` | `c7a3fa0825f74ceead4693868378613b` | `conversation-release` |
| Conversation 2 | `73f9f43aca3d4a2baa8d249b3e1e39e8` | `c7a3fa0825f74ceead4693868378613b` | `conversation-release` |
| Logistic | `afb3aad72592408a989e29d79baae294` | `94d636fc0e5b4d26bb2d6aca761d7c42` | `classifier-release` |
| Forest | `55a62f98ceb1401ab95321fa71e243c0` | `94d636fc0e5b4d26bb2d6aca761d7c42` | `classifier-release` |

Each body also specifies `"seed": 7`, `"concurrency": 4` and
`"timeout_s": 30.0`. The conversation application has simulator seed 42.
The command stores the assigned run IDs in a ledger and follows those same
IDs if resumed. If a submit response is lost, it reconciles against recent
runs before considering another submission.

For outcome verification, retrieve `GET /runs/{id}`,
`GET /runs/{id}/report`, and `GET /runs/{id}/results`. Compare the two
conversation runs by case and behavioral check. Report changes in verdict
and score separately. Report TTFT p50/p95 and the latency gate separately
from behavioral repeatability. For each classifier, reconcile case labels
and predicted probabilities, then verify AUC, F1, accuracy, Brier and
reliability bins, age-group fairness numerators and denominators, PSI bin
counts and each seeded bootstrap interval. Record any ERROR or missing
evidence and retain the actual decision and exit code.

Read-only audit checks can be repeated from the repository root using these
commands.

```bash
backend/.venv/bin/python .plans/release-review/verify_conversation.py \
  data/testsets/conversation-faq-v1.jsonl
backend/.venv/bin/python .plans/release-review/reconcile_classifier.py \
  --output /tmp/classifier-reconciliation.json
```
