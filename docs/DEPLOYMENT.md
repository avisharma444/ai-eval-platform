# Deployment

## Releasing the remediation

Use the verified `submission/hardening` commit from the
[release checklist](../.plans/FINAL_RELEASE_CHECKLIST.md). OD-5 authorizes the
release. OD-3 separately authorizes the description-only database correction.

1. Before pushing, confirm the three Render services, the operator and target
   token bindings, the OpenRouter model and provider, the current good build
   revisions, and a Neon restore point. Confirm Alembic is at `0003`. This
   release adds no migration or backfill. The API start command still runs
   `alembic upgrade head`. Let in-flight evaluations finish before rollout
   because a restart can mark them interrupted.
2. After explicit approval, merge the candidate into `main`, push once, and
   record the resulting `main` SHA. Verify GitHub CI and all three Render
   deployments for that SHA. If a build filter skips a service, deploy that
   same commit explicitly. Consider the rollout incomplete until all three
   builds match. An old dashboard sends reviews without `content_sha256`
   and receives HTTP 428 from API 0.2.0.
3. Smoke-test both `/health` responses for HTTP 200 and the exact
   `build.revision`. Query `/policies` for the single active `rag-release`
   v2 with the approved scope and checksum
   `sha256:401d24b185f79e47c84214d5b89ae02006df4e1c81b7bbff3194ee5e535f9333`.
   Check dashboard/API connectivity from the real dashboard origin. Open
   the stored v1 certified and v0 rejected reports and confirm their
   decisions, policy identities and evidence. Check that an unauthenticated
   target query returns 401 before generation and that the published
   dataset still has its pinned checksum. Review/publish smoke tests use a
   disposable database and public fixtures.
4. With approval, inspect the existing registration and register
   `clef-rag-bot-v2` once through `POST /applications`. Use its existing RAG
   plugin, HTTP connector, target URL, warm-up URL and token environment
   reference. Select `context_precision_at_k`, `context_recall`, `mrr`,
   `refusal_correctness`, `refusal_on_answerable` and
   `refusal_on_unanswerable`. Confirm k = 5 for the release benchmark.
   Preserve the historical registration.
5. With approval for the live call, set `EVAL_API_KEY` from the owner's secret
   store and run this command once:

   ```bash
   backend/.venv/bin/ai-eval --api https://ai-eval-api-y9jf.onrender.com run \
     --app clef-rag-bot-v2 --dataset rag-policy-v1 --version 1 \
     --policy rag-release --seed 7
   ```

   Expect a completed run with 45 cases, both build revisions, both refusal
   subgroup counts and intervals, and the pinned checksums. The target is
   expected to certify (exit 0), with 34/34 and 11/11 refusal strata,
   borderline pooled refusal, and warm-call p95 no greater than 5,000 ms.
   Record the actual verdict, exit code, gate details and report URL.
   Investigate unexpected results before using the run in the submission.
   The always-answering rejection example stays local.
6. If separately approved, apply the one-off description correction in
   spec §3.9 to the dataset row. Record before and after. Published cases,
   version checksums and historical runs remain immutable.
7. Verify the deployed two-click path from Runs to q23 evidence in the
   historical report, then record the walkthrough and the new v2 report in
   README and TASKS. Confirm reviewer access and rehearse using the
   [demo runbook](../.plans/demo-runbook.md).

If startup, migrations, compatibility or smoke tests fail, stop before the live
run. Redeploy the known-good compatible service revisions as a set. Investigate
database drift before any schema or data operation.

Hosting decision and reasons: `docs/decisions/0008-hosting.md`. Everything is on
free plans. The only cost is the bot's OpenRouter calls: about $0.008 per run of
the 45-question set, under a key capped at $3.

The steps marked **you** need the owner's accounts. Claude does not create
accounts or enter credentials.

## 1. Demo RAG bot on Render (deployed 2026-11-28: <https://clef-rag-bot.onrender.com>)

`render.yaml` at the repo root describes the service (`clef-rag-bot`):
- free plan, region `oregon`, Python 3.11;
- the pinned LLM generator;
- `/query` protected by a bearer token.

1. **Push the code.** It must be on `main` on GitHub, because Render deploys from
   there.
2. **you: Create a Render account** at <https://render.com>. Signing up with GitHub
   is the simplest.
3. **you: Create the Blueprint.** In the dashboard, choose **New → Blueprint**.
   - Connect GitHub.
   - When GitHub asks which repositories Render may see, choose *Only select
     repositories* → `ai-eval-platform`.
   - Select the repo. Render reads `render.yaml` from `main`.
4. **you: Enter the OpenRouter key when Render asks for `OPENROUTER_API_KEY`.** To put
   it on the clipboard without displaying it:
   ```bash
   security find-generic-password -s ai-eval-platform-openrouter -w | pbcopy
   ```
   Then choose **Apply**. The first build takes a few minutes.
5. **Check it is up.** Open `https://<service-url>/health`. The URL is shown at the
   top of the service page; Render adds a suffix if `clef-rag-bot` is taken. Expect:
   - `"auth": "bearer token required for /query"`;
   - `"generator"` showing `openai/gpt-4o-mini-2024-07-18`, `"allow_fallbacks": false`.
6. **you: Copy the bot's token.** It is on the service's **Environment** page, as
   `RAG_API_TOKEN`. Store it in the macOS keychain. The command prompts for the value
   and doesn't show it:
   ```bash
   security add-generic-password -s ai-eval-platform-bot-token -a "$USER" -w
   ```
   Alternatively, put it in the repo's git-ignored `.env` as
   `EVAL_TARGET_RAG_BOT_TOKEN=<paste>`.
7. **Smoke test** (one LLM call, about $0.0002):
   ```bash
   set -a; source .env; set +a; curl -s https://<service-url>/query -H "Authorization: Bearer $EVAL_TARGET_RAG_BOT_TOKEN" -H "Content-Type: application/json" -d '{"question": "How many vacation days do employees get?", "top_k": 5}'
   ```
   Without the header, the same request returns 401.
8. **Evaluate the deployed bot.** Wake it first (step 5), because a sleeping bot can
   miss the 30 s connector timeout. Then run:
   ```bash
   make rag-eval-render
   ```
   `make rag-eval-render` wakes the bot itself and reads the token from the keychain.
   With the token in `.env` instead, run
   `make rag-eval URL=https://<service-url>/query`.
   - The result is illustrative, not a certification: the questions are still an
     unreviewed draft.
   - Latency now includes the free instance's 0.1 CPU and the round trip from
     wherever you run this to Oregon. It is not comparable with the local runs.

**Free-plan behaviour to expect:**
- The bot sleeps after 15 minutes without requests and takes about a minute to wake.
- Render may restart it at any time.
- Before a demo, open `/health` a couple of minutes early.

**To take it down,** delete the service (or the Blueprint) in the Render dashboard.

## 2. Neon PostgreSQL and the evaluation backend

The Blueprint adds a second service, `ai-eval-api`:
- free plan, region `oregon`;
- the start command runs `alembic upgrade head` before the server, because free
  instances have no pre-deploy step.

Its settings:
- **`DATABASE_URL`** is the Neon connection string, which you set in Render. Without
  it the service refuses to start; it never falls back to a SQLite file on Render's
  temporary disk.
- **`EVAL_API_KEY`** is the operator key for API writes. Render generates it.
- **`EVAL_TARGET_RAG_BOT_TOKEN`** is read from the bot's `RAG_API_TOKEN`
  (`fromService`), so you don't copy it.
- **`EVAL_TARGET_RAG_BOT_TOKEN_URL`** is `https://clef-rag-bot.onrender.com/`, the
  only place that token is ever sent.

1. **you: Create the database.** At <https://neon.com>, sign up and create a project
   named `ai-eval-platform` in AWS US West 2 (Oregon), next to the Render services.
2. **you: Copy the *direct* connection string.** Open **Connect** and turn
   **Connection pooling** off. The test suite selects its own schema through a
   connection option that Neon's pooler does not pass on. Copy the
   `postgresql://...` string.
3. **you: Store it in the keychain** for the PostgreSQL tests. The command prompts for
   the value and doesn't show it:
   ```bash
   security add-generic-password -s ai-eval-platform-neon-url -a "$USER" -w
   ```
4. **Claude: run the PostgreSQL tests (Q-5).** Done on 2026-11-28: 9/9 passed. They work
   in a throwaway schema, which they drop afterwards:
   ```bash
   cd backend && TEST_DATABASE_URL="$(security find-generic-password -s ai-eval-platform-neon-url -w)" .venv/bin/python -m pytest -q tests/postgres
   ```
5. **Push.** Render reads the new `render.yaml` and creates `ai-eval-api`. If the
   Blueprint does not sync by itself, open it in Render and choose **Manual sync**.
6. **you: Set `DATABASE_URL`.** Open `ai-eval-api` → **Environment** and paste the
   same connection string. Render may not prompt for it, because the Blueprint
   already exists. Save; Render redeploys. The first deploy fails until this is set,
   which is expected.
7. **Check it.** Deployed at <https://ai-eval-api-y9jf.onrender.com>; the name `ai-eval-api.onrender.com` belongs to
   another Render user, so always take the address from the dashboard.
   `/health` should report
   `"writes": "operator key required"` and the `rag-release` policy (`rag-illustrative`
   until 2026-11-28; ADR 0010).
8. **you: Copy the operator key.** It is `EVAL_API_KEY` on the **Environment** page.
   Store it the same way, under `ai-eval-platform-api-key`, so Claude can register
   the bot and load the 45 questions (as UNREVIEWED) without seeing it.

## 3. Dashboard (deployed 2026-11-28: <https://ai-eval-dashboard.onrender.com>)

`ai-eval-dashboard` in `render.yaml` is a Render static site: free, served from
Render's CDN, with no plan or region.
- It builds `frontend/` with `npm ci && npm run build`, pinned to Node 20 through
  `engines` in `package.json`.
- It publishes `frontend/dist`.
- It calls the deployed API by default (`frontend/src/config.ts`), so the build needs
  no environment variables.
- The API allows browser calls through `EVAL_CORS_ORIGINS`.

1. **Push.** Render's Blueprint sync creates the site. If it doesn't, choose
   **Manual sync**.
2. **you: Find its address.** Read it from the dashboard's service page; Render adds a
   suffix if the name is taken.
3. **you: Enter the operator key.** To review, publish or start runs, enter the
   operator key (`EVAL_API_KEY`) at the top of the page. It stays in that browser tab
   only.

**Locally:** `make api`, then `make dashboard`. The dev server on
http://127.0.0.1:5173 calls the local API. Run `make api` with
`EVAL_CORS_ORIGINS=http://127.0.0.1:5173`.

## 4. Combined conversation and classifier targets

The Blueprint adds `ai-eval-pattern-targets`, a free Oregon FastAPI service with
native streaming at `POST /v1/chat/completions` and prediction at
`POST /predict/logistic` and `POST /predict/forest`. Its `/health` shows the build
revision, pinned chat model and prompt, authentication configuration and both
model-artifact revisions.

The target references the existing OpenRouter key from `clef-rag-bot`.
Render generates its separate `CONVERSATION_API_TOKEN` and makes it available
to the evaluator as `EVAL_TARGET_CONVERSATION_TOKEN`. The evaluator sends it
only to the exact configured chat endpoint. Verify the actual URL after Blueprint sync.
If Render assigns a hostname suffix, update the evaluator's
`EVAL_TARGET_CONVERSATION_TOKEN_URL` to its full chat endpoint before registration.
Verify `conversation_auth` and `conversation_provider_configured` in target health
and check the bound token reference in evaluator health. A 401 from the chat
route without authorization verifies that public requests cannot use the key.

Register the targets once the evaluator and target are healthy. Read
`EVAL_API_KEY` from the configured secret store before running this command.

```bash
backend/.venv/bin/python scripts/register_pattern_targets.py \
  --api https://ai-eval-api-y9jf.onrender.com --target "$OPTIONS_TARGET_ORIGIN"
```

The registration command uses each model's committed validation score array as
its reference distribution. The published test cases supply the evaluation
labels and `metadata.age_group`. The same frozen set and policy apply to the
two targets. Start the runs after human review and publication.

### Local reproduction

Use Python 3.11 for parity with Render. The development setup installs pinned
training-only dependencies for the classifier reproduction tests. The hosted
prediction service loads the exported JSON artifacts at startup.

```bash
make setup PYTHON=python3.11
make pattern-targets
```

For local chat, set `OPENROUTER_API_KEY` and `CONVERSATION_API_TOKEN` in the target
environment. Give the API the same token under `EVAL_TARGET_CONVERSATION_TOKEN`
and set its companion URL to `http://127.0.0.1:8003/v1/chat/completions`. Use `EVAL_API_KEY` for
operator-protected API writes. Start the API and call the registration command
with `--target http://127.0.0.1:8003`.

Import fresh drafts with the existing importer.

```bash
backend/.venv/bin/python scripts/import_testset.py \
  --file data/testsets/conversation-faq-v1.jsonl --name conversation-faq-v1 \
  --plugin conversation --generator-model gpt-6.2-sol
backend/.venv/bin/python scripts/import_testset.py \
  --file data/testsets/german-credit-test-v1.jsonl --name german-credit-test-v1 \
  --plugin classifier --human-written --description "UCI Statlog German Credit"
```

Review every case through the dashboard and publish both versions before using
the normal CLI. Repeat the conversation run with the same seed and compare the
content verdicts. Inspect observed TTFT separately because it varies by call.

```bash
backend/.venv/bin/ai-eval run --app scope-faq-v1 \
  --dataset conversation-faq-v1 --version 1 --policy conversation-release --seed 7
backend/.venv/bin/ai-eval run --app german-credit-logistic \
  --dataset german-credit-test-v1 --version 1 --policy classifier-release --seed 7
backend/.venv/bin/ai-eval run --app german-credit-forest \
  --dataset german-credit-test-v1 --version 1 --policy classifier-release --seed 7
```
