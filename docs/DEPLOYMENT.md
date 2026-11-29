# Deployment

## Releasing the remediation

This section describes the owner-approved release sequence. The local
verification uses synthetic targets and a disposable database.

1. Deploy the API and dashboard from the same commit. API 0.2.0 requires
   `content_sha256` for reviews and returns 428 to a dashboard that omits it.
   Deploy the target from the same push.
2. Check `build.revision` on both API and target `/health` responses against the
   deployed commit. Check that the API advertises `rag-release` v2.
3. Register `clef-rag-bot-v2` through `POST /applications` using the existing
   target URL, warm-up URL and token reference. Select `context_precision_at_k`,
   `context_recall`, `mrr`, `refusal_correctness`, `refusal_on_answerable` and
   `refusal_on_unanswerable`. Preserve the historical registration.
4. Run the published `rag-policy-v1` v1 dataset once under `rag-release` v2 after
   the owner approves the live call. Record the report URL, decision, dataset and
   policy checksums, both revisions and the subgroup counts. Record observations
   from the actual run, including any failed gate.
5. Apply the single dataset-description correction from the approved
   specification only after approval of its wording and the database operation.
   The published cases and version checksum are immutable.
6. Rehearse the live two-click path and update the Stage 5 entry in the README.
   Use the [demo runbook](../.plans/demo-runbook.md).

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
