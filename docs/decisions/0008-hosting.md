# 0008 — Hosting: Render (free) for services, Neon (free) for Postgres

**Status:** accepted (2026-11-27, owner's choice). Resolves Q-3. Gives Q-5
(PostgreSQL unverified) a database to verify against once the backend uses one.

**Context.** R-01 and D-1 require the service to be deployed on the internet. There
are three things to host:
- the evaluation backend (FastAPI), which runs evaluations in the background;
- its frontend;
- PostgreSQL.

The demo RAG bot is the application under test. It should be a separate public
service, so the evaluator reaches it the way it would reach a client's
application. Budget: free tiers. The only paid item is the OpenRouter key, which
has a $3 limit.

**Decision.**

| What | Where | Status |
|---|---|---|
| Demo RAG bot | Render free web service `clef-rag-bot`, region `oregon` | **Live** at <https://clef-rag-bot.onrender.com> (2026-11-28) |
| Evaluation backend | Render free web service `ai-eval-api`, same region | **Live** at <https://ai-eval-api-y9jf.onrender.com> (2026-11-28) |
| Dashboard | Render static site `ai-eval-dashboard` (free, CDN) | **Live** at <https://ai-eval-dashboard.onrender.com> (2026-11-28) |
| PostgreSQL | Neon free plan, AWS US West 2 (Oregon) or the nearest region Neon offers | **Live** (PostgreSQL 18.7, us-west-2), 2026-11-28 |

The whole Render setup is one Blueprint file in the repository (`render.yaml`).
Anyone reviewing the project can read exactly what is deployed and how.

**Why.**
- **Render's own free Postgres would expire.** It is deleted after 30 days plus a
  14-day grace period. That is too close to the submission and demo. Neon's free
  plan has no expiry.
- **Render runs an ordinary long-lived process.** A run started by one request can
  carry on after that request returns, which the background run service needs.
  The free-tier caveats are listed below.
- **The bot gets its own public URL and its own secrets.** The evaluator holds no
  key for the target, and the bot never sees the evaluator's database.

**Rejected.**
- **Render's free Postgres:** expires (see above).
- **Railway Hobby:** about $5 a month and nothing sleeps. The owner chose to stay on
  free tiers.
- **Google Cloud Run:** by default, CPU is allocated only while a request is being
  served, so background runs would stall.

**Facts the design must respect** (Render's own docs, read 2026-11-27: `/docs/free`,
`/docs/web-services`, `/docs/python-version`, `/docs/blueprint-spec`):
1. **Spin-down and restarts.** A free web service spins down after 15 minutes with no
   *inbound* traffic and takes about a minute to start again. The docs also say Render
   "might restart a Free web service at any time".
   *For Phase 3:*
   - Run state lives in the database, never only in memory.
   - The initial proposal turned unfinished cases into `ERROR`. ADR 0009
     supersedes that proposal. Startup marks queued and running runs
     `INTERRUPTED`. They retain no results or certification decision.
2. **Cold start versus the connector timeout.** The first request after the bot has
   slept can take longer than the connector's 30 s timeout, and those cases would
   be recorded as `ERROR`. That is a hosting effect, not the bot's behaviour.
   - Until Phase 3: wake the bot (`GET /health`) before a run.
   - Phase 3 adds a warm-up step before timing starts. The report will disclose it.
3. **No persistent disk on free services.** So:
   - nothing is stored on the instance's filesystem;
   - SQLite is for tests and local development only;
   - the deployed backend uses `DATABASE_URL` (Neon).
4. **Small instance.** A free instance is 0.1 CPU with 512 MB of memory.
   - Latency measured against the deployed bot is not comparable with the local
     runs in ADR 0007.
   - Release latency thresholds (Q-6) should be set against the deployment that will
     actually be certified.
5. **Pinned Python.** New Render services default to Python 3.14. The repo pins
   `3.11` in `.python-version`, the version the tests run on. A `PYTHON_VERSION`
   environment variable would need a full patch version.
6. **Port.** The service binds `0.0.0.0:$PORT`. Render sets `PORT`, default 10000.
7. **Not for production.** Render says free instances are not for production
   applications. This deployment is a prototype for review, not a production service.

**Protecting the public bot.** Without protection, anyone who finds the URL could
spend the OpenRouter key.
- **The bot requires a bearer token.** When `RAG_API_TOKEN` is set, `/query` requires
  `Authorization: Bearer <token>` and answers 401 before any LLM call.
  - The token is compared in constant time.
  - A blank value stops the bot at startup; it never leaves `/query` open.
  - `/health` stays open for Render's health check. It reports that auth is on,
    never the token.
- **Neither secret is in the repository.** Render generates the token
  (`generateValue: true`, a random 256-bit value). The OpenRouter key is
  `sync: false`, so Render asks for it once, in its dashboard. A test fails if
  either secret ever appears in `render.yaml`.
- **The evaluator sends the token by reference.** The RAG connector is given
  `auth_token_env`, the *name* of an environment variable, so stored run
  configurations never hold the token. Only names starting with `EVAL_TARGET_` are
  accepted. Otherwise whoever can start a run could have any server secret (the
  database URL, an LLM key) sent to a URL of their choice.

**Residual risk.**
- **Holding the token is enough to spend the key.** The key's $3 limit at OpenRouter
  is the hard cap.
- **A target token can be pointed elsewhere.** Whoever can start runs on the
  evaluator could still send a target token to a URL they choose. The evaluator
  API therefore needs its own access control (Phase 3). The alternative is to bind
  each token to its host.

**Consequences.**
- **Sign-ups are the owner's.** The owner creates the Render and Neon accounts,
  authorises Render's access to the private repository, and pastes the OpenRouter key
  into Render. Step-by-step instructions are in `docs/DEPLOYMENT.md`.
- **Deploys follow `main`.** Every push to `main` that touches the bot's files
  redeploys it (`autoDeployTrigger: commit` with a `buildFilter`).
- **Before a demo,** open both URLs a minute or two early. Alternatively, move to a
  paid instance for that week (about $7 per service per month, per third-party
  sources; not checked against Render's pricing page).

**Live check (2026-11-28, commit `3bc5395`).**
- **The Blueprint built unchanged.**
- **`/health`** reported the same corpus checksum and LLM pins as the local bot.
- **`/query`** returned 401 without the token.
- **Same 45 draft questions, k = 5, run from the owner's Mac:**

| | Local LLM bot (ADR 0007) | Deployed bot |
|---|---|---|
| precision@5 / recall / MRR | 0.518 / 0.971 / 1.000 | 0.518 / 0.971 / 1.000 |
| refusal correctness | 1.000 (45/45) | 1.000 (45/45) |
| errors | 0 | 0 |
| latency p50 / p95 | 1.8 / 2.4–2.7 s | 2.3 / 3.0 s |
| cost | $0.0077 | $0.0077 |

The extra latency comes from two things, not separated here:
- the free instance's 0.1 CPU;
- the round trip from the Mac to Oregon.

The deployed evaluator will run in the same region, so its measurements will
differ again. This is why Q-6 thresholds should be set against the deployment that
is certified.

**The backend (2026-11-28).**
- **Migrations run before the server starts.** `render.yaml` runs
  `alembic upgrade head` and then uvicorn, because free instances have no pre-deploy
  step.
- **Two settings come from Render, and neither is written in the file.** Render
  generates `EVAL_API_KEY`. `EVAL_TARGET_RAG_BOT_TOKEN` is read from the bot's
  `RAG_API_TOKEN` (`fromService`).
- **The backend refuses to fall back to SQLite on Render.** Without `DATABASE_URL` it
  refuses to start, because SQLite on a free instance's disk would lose every run at
  the next restart. Render always sets `RENDER=true`, which is how the backend
  detects it.
- **A target token goes only to its target.** The connector sends a token only to the
  prefix in `<name>_URL`: same scheme, host and port, with the path under the
  prefix's path. Without that variable the token is never sent. This replaces the
  "residual risk" above: an operator can no longer point the bot's token at another
  URL. Rehearsed locally: 180 ERROR results, and no request made.
- **Each run can wake a sleeping target first** (`warmup_url`). The backend GETs the
  URL with a 120 s timeout before any timed call and stores the outcome on the run.
  A failed warm-up does not stop the run. In the rehearsal the bot was asleep and
  took 24.6 s to answer the warm-up. The run then completed with no errors, p95 3.2 s.

**The backend went live (2026-11-28, commit `3c345c1`).**
- **First deploy:** it failed as designed, refusing to start without `DATABASE_URL`.
  After the owner set the Neon URL, the migrations ran on Neon (0001 → 0003) and the
  service started.
- **A different address.** Its address is `https://ai-eval-api-y9jf.onrender.com`, not
  `ai-eval-api.onrender.com`: that name belongs to another Render user, so Render
  added a suffix. A deployment's address must be read from the dashboard, never from
  its name (AI_LOG W-12).
- **Checked with read requests only:**
  - `/health` and `/plugins` match this service;
  - the policy checksum matches the pinned `rag-illustrative`;
  - writes without the key are refused with 401.
- **Set up with the operator key:**
  - the bot is registered as `clef-rag-bot`, with its warm-up URL and
    `auth_token_env`;
  - the 45 questions are loaded as dataset `rag-policy-v1` (draft v1, GENERATED,
    all UNREVIEWED).
- **Not yet verified:** that `EVAL_TARGET_RAG_BOT_TOKEN` arrived through `fromService`.
  `/health` now reports each target token's presence and allowed URL, never its value,
  so that can be checked once this change is deployed.

**First certification run on the reviewed set (2026-11-28).**
- **First attempt, `689d8c89128a4730bdc53fa8e8d68371`: no usable result.** The bot was asleep. Called from
  the backend, Render answered 502 at once while the bot booted, and the warm-up's
  single request did not wait. So all 180 checks were ERROR, and the decision was
  NOT_CERTIFIED, as designed. The warm-up now retries 5xx answers and connection
  errors for up to 120 s (AI_LOG W-15).
- **Second run, `667702c8faaf4db086d2b493b79526cd`, with the bot awake:**
  - precision@5 0.524, recall 0.985, MRR 0.971, refusal 45/45, p95 3,143 ms;
  - NOT_CERTIFIED on the illustrative latency gate.

**Waking the bot has to come from outside Render (2026-11-28).**
- **What the live CLI run showed.** The backend's warm-up retried 24 times over 118 s,
  and every answer was 502: the bot never woke. One request from outside Render then
  woke it in 17 s.
- **Our reading.** Requests from the backend, which is inside Render, do not wake a
  sleeping free service. Render's docs do not say this; it is what we observed.
- **What changed.** `ai-eval run` and the dashboard's "Start run" now request the
  application's warm-up URL from the user's side first. The CLI waits for an answer;
  the dashboard sends the request and does not wait. The backend's warm-up then waits
  while the bot boots.
- **The two runs with no usable result,** where every check was ERROR because of 502s,
  stay in the history as evidence: `689d8c89` and `7e982dac`.
