# Deployment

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

## 2. Neon PostgreSQL and the evaluation backend (when the API exists, Phase 3)

1. **you: Create a Neon account and a database.** At <https://neon.com>, create a
   project `ai-eval-platform` in AWS US West 2 (Oregon), or the nearest region
   offered, so it sits next to the Render services.
2. **you: Copy the connection string.** In Render, paste it as `DATABASE_URL` when
   the backend service is added to the Blueprint (it will be `sync: false`, like the
   key).
3. **Postgres verification (Q-5).** The same database lets the migration and
   persistence tests run against real PostgreSQL instead of SQLite. Phase 3 adds that
   test run.

## 3. Frontend (Phase 5)

A Render static site in the same Blueprint, pointing at the backend's URL.
