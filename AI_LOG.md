# AI usage log

Kept during the build, not reconstructed at the end. Only real interactions and
real mistakes are recorded.

## Tools

| Tool | Used for |
|------|----------|
| ChatGPT | First drafts of the V1 system design and the agent-harness plan. |
| Claude Code (Claude Opus 5.5, desktop app) | The rest of the build. It reviewed the drafts against the brief and wrote the harness (`AGENTS.md`, `CLAUDE.md`, rules, agents, skills, hooks) and the requirements traceability. It then wrote the code and tests of every phase (core, dataset lifecycle, RAG plugin and demo bot, runs and API, dashboard, CLI), the deployment, the draft question set and the docs. |
| Claude Code subagent `independent-reviewer` | A read-only review of the stored-runs and API work, whose findings were fixed with tests (ADR 0009 §6). The `test-engineer` agent is defined but no use of it is recorded. |
| Codex | Independent audit of the evaluator, review workflow, metrics and submission claims. After the A–C integration checkpoint, implemented the dashboard and demo-readiness work and rehearsed against the integrated local API. |
| OpenRouter, `openai/gpt-4o-mini-2024-07-18` | Not a development tool: the LLM inside the application under test, which writes the bot's answers (ADR 0007). |

## Rules files written for the AI

- `AGENTS.md`: shared instructions and the 14 architectural invariants.
- `CLAUDE.md`: imports `AGENTS.md`, adds Claude Code specifics.
- `.claude/rules/{core,plugins,testing}.md`: path-scoped rules.
- `.claude/agents/{independent-reviewer,test-engineer}.md`.
- `.claude/skills/{implement-feature,review-architecture,verify-assignment}/SKILL.md`.
- `.claude/hooks/{protect-files,post-edit-check}.sh`, wired in `.claude/settings.json`.
- `.claude/settings.json`: the owner enabled `jmo-workflow@jmo-skills` project-wide on 29 November 2026 (`6c4d71c`).

## Places the AI was wrong

**The two that matter most (D-4)** were chosen by the owner:
- **W-3:** Claude's immutability guard let a published test set be changed, or even
  unpublished, after a database rollback. It was caught by a test written before the
  guard was trusted.
- **W-14:** Claude's test set dropped conditions from six expected answers, and its
  own pre-check passed them. The human review caught them.

One was caught by a test and one by a person, and each threatened a core promise of
the service: frozen test sets (R-03) and reviewed cases (R-04). The other entries
are kept as the full record.

### W-1 — The design draft deferred a mandatory requirement (uncertainty)

- **What the AI proposed:** V1 scope excluded "advanced statistical certification
  policies", and `MetricResult` had no field for an interval or confidence.
- **Why it was wrong:** the brief lists "uncertainty stated where it exists:
  intervals, and low-confidence flags instead of guesses" under what the system
  must demonstrate, for every option, not just Option C.
- **How it was caught:** requirement traceability. Claude Code transcribed the
  brief into numbered requirements (`docs/REQUIREMENTS.md`) and mapped each to
  the design; R-16 had no home.
- **Fix:** seeded bootstrap intervals and low-confidence flags in the generic
  aggregation, plus borderline flags in certification. Tests:
  `test_aggregation.py::test_small_sample_is_flagged_low_confidence`,
  `test_certification.py::test_gate_is_borderline_when_interval_straddles_threshold`.

### W-2 — The design draft's contracts could not represent a crashed target

- **What the AI proposed:** `Connector.execute()` returns an `Observation` with
  `payload` and `latency_ms`, and no error field.
- **Why it was wrong:** the draft's own definition of done says "target endpoint
  crashes → recorded as ERROR", but a crash produces no observation in that
  contract. Connectors also reported their own latency, so p50/p95 would mean
  different things per plugin.
- **How it was caught:** walking each definition-of-done scenario through the
  contracts before writing code.
- **Fix:** connectors return `ConnectorOutput`; the core times the call and builds
  the `Observation`, with an `error` field for exceptions, timeouts and contract
  violations. Test:
  `test_orchestrator.py::test_connector_crash_becomes_error_results_not_exception`.
### W-3 — Claude's immutability guard could be bypassed after a rollback (strongest candidate)

- **What the AI wrote:** a SQLAlchemy `before_flush` guard meant to stop any change
  to a published dataset version. It decided "was this version already
  published?" from the ORM's in-memory attribute history.
- **Why it was wrong:** that history is empty once an object has been expired,
  which happens after every rollback. An expired published version could then
  have its checksum overwritten, or its `status` set back to `DRAFT` (silently
  unpublishing it), and the guard let both through. This would have broken R-03,
  the core promise that published test sets are frozen.
- **How it was caught:** a test written *before* the guard was trusted,
  `test_published_cases_cannot_change_even_when_the_service_is_bypassed`, tries
  four ways around the service. The third (forging the checksum after a rollback)
  did not raise. 21 of 22 lifecycle tests passed; the one that failed was the one
  that mattered.
- **Fix:** the guard reads the stored status from the database inside the flush
  instead of trusting in-memory state. Regression tests:
  `test_a_published_version_cannot_be_unpublished_by_resetting_its_status`,
  `test_a_case_cannot_be_moved_out_of_a_published_version`. The exact original
  logic is one of the injected bugs in `scripts/mutation_check.py`, so it cannot
  quietly come back.

### Tooling note (not an AI error) — Alembic autogenerate emitted an unimportable migration

Alembic's autogenerate rendered the JSONB variant as
`postgresql.JSONB(astext_type=Text())` without importing `Text`, so
`alembic upgrade` would have crashed with `NameError` at deploy time. Caught by
`tests/integration/test_migrations.py` (written before the migration was
trusted), then fixed by hand. Generated code, from AI or from tools, gets a test
that runs it.
### W-4 — A lint auto-fix silently changed retrieval behaviour (caught by reading the diff, not by tests)

- **What the AI did:** to silence a ruff warning on the BM25 stopword list (a
  multi-line string passed to `.split()`), Claude appended `# noqa: SIM905` with
  `sed`, but on the line that *opens* the triple-quoted string, so the comment
  became part of the string. `ruff --fix` then rewrote the string as a list
  literal, adding `"word"`, `"list"`, `"text"`, `"reads"`, `"better"`, `"noqa:"`
  and `"#"` as stopwords.
- **Why it mattered:** questions containing those words would silently lose them
  during retrieval. Every test still passed.
- **How it was caught:** the editor reported that the auto-fix had modified
  `retriever.py`, and the shown diff had `"noqa:"` and `"SIM905"` inside the
  stopword set. Reading what an automated fix changed, rather than trusting a
  green run, is what caught it.
- **Fix:** rebuilt the list as a clean literal (112 function words) and added
  `test_stopwords_are_function_words_only`, so the suite now fails if
  content words become stopwords.

### W-5 (minor) — Over-strict tests written by the AI

Two first-draft assertions in the demo-bot tests were wrong, not the code: one
treated the plain-text mention "github.com/clef/handbook" as an unstripped link,
the other treated a Trello URL written in a policy's prose as one. Each failure
was investigated against the corpus (`grep`) before the test was narrowed to
what the cleaner actually promises (no Markdown link syntax, no table markup).
Recorded because "make the test pass" is the moment a test is most often
weakened; here the code was checked first.

### W-6 (minor) — A refusal rule with no test of its own (caught by the mutation check)

The first "bot never refuses" mutation replaced the whole refusal expression, so
it proved that *some* refusal was tested but not that the coverage gate was.
Splitting it while adding the LLM generator exposed the gap: removing the gate
left every test green. Added
`test_rag_demo.py::test_weakly_supported_question_is_refused_by_the_coverage_gate`
(retrieval finds text, coverage is below 0.5, the bot refuses), and the
mutation is now caught. Lesson: a coarse mutation can hide an untested branch.

### W-7 — Claude's uncertainty reporting claimed certainty at 100% (caught by reading a live run; fixed in core 0.2.0)

- **What the AI wrote:** the core's aggregation gives every score a 95%
  percentile-bootstrap interval (the fix for W-1).
- **Why it is wrong:** when every per-case value is identical, every resample has
  the same mean, so the interval collapses to a point. The LLM bot's refusal
  correctness (45/45) was reported as `[1.000, 1.000]`, and MRR likewise.
  45 cases cannot rule out a true rate of about 0.92 (the Wilson interval), so the
  report states certainty it does not have. That undermines R-16, the requirement
  W-1 was meant to fix.
- **How it was caught:** reading the first live run's output. No test covers the
  all-pass case.
- **Status:** fixed on 2026-11-28 with the owner's go-ahead (P-12), in core 0.2.0:
  - pass rates carry a Wilson interval;
  - a zero-width interval is not reported, and the metric is flagged low-confidence;
  - a value on its bound with no interval is borderline.
  The deployed bot's 45/45 refusal is now 0.921–1.0, borderline against the 0.95 gate.

### W-8 (minor) — Claude overwrote a test file it had not re-read (caught by the tool's reply)

While adding connector auth tests, Claude wrote `backend/tests/plugins/test_rag_connector.py`
as if it were new. It already held five connector tests from Phase 4, written
earlier in the same session but no longer in view after the context was summarised.
The write tool's reply said "updated", not "created". Claude checked, recovered the
five tests from the session transcript, and merged them back with the new ones.
The directory is untracked in git, so nothing else would have caught it. Had the
reply been missed, five tests would have been silently deleted, against the rule
never to delete a test. Lesson: list the directory before writing a test file.

### W-9 (minor) — The hosting recommendation understated what Render's free plan does to a running evaluation

When asked where to host, Claude said a Render service stays "an ordinary
always-running process while awake, so a run can keep going". That rested on
third-party write-ups. Render's own free-plan page, read before writing
`render.yaml`, adds two things:
- spin-down counts only *inbound* traffic;
- Render "might restart a Free web service at any time".

So a background run can be killed mid-way. The recommendation still stands, but
Phase 3 now has to mark interrupted runs on startup and warm the target before
timing (ADR 0008, `docs/TASKS.md`).

### W-10 — Claude claimed a PostgreSQL-only bug that could not exist (caught by reading the mutation output)

- **The claim.** While adding the run tables, Claude widened the new enum columns to
  30 characters, because `INSUFFICIENT_EVIDENCE` is 21 and the existing helper made
  20-character columns. It told the owner the short column would have passed every
  SQLite test and failed only on PostgreSQL. It also added a test "proving" every
  value fits its column, and a mutation for it.
- **Why it is wrong.** SQLAlchemy refuses an enum length shorter than the longest
  value as soon as the model is defined. The short column fails at import, on any
  database. Widening the column was still necessary, but only for the code to load.
- **How it was caught.** The mutation check reported the mutation as caught but
  printed no failing test. Running it by hand showed the "catch" was an import error
  in `conftest.py`, not the new test.
- **Fix.** The redundant test and the mutation were removed. The comments in
  `models.py`, migration 0002 and ADR 0009 were corrected.
- **Lesson.** A mutation counted as caught is not evidence until the failing test is
  named.

### W-11 (minor) — A "runs only once" test that could not see a second run (caught by the mutation check)

The first `test_a_run_executes_at_most_once` executed the same run twice and
asserted 12 observations and one decision. With the start-once guard removed, the
second execution replaced every stored result, and the counts stayed the same, so
the mutation survived (42/43). The test now snapshots the run's timestamps and every
stored record id after the first execution, and requires them unchanged after the
second. Same lesson as W-6: a count is a weak witness.

### W-12 — Claude sent a write request to a stranger's service (caught by reading the reply)

- **What happened.** Render's Blueprint sync said "Resources already up to date".
  Claude assumed the new backend would live at `https://ai-eval-api.onrender.com`,
  after its service name. That address answered 200. To confirm it was the
  deployment, Claude's next probe included a write: `POST /datasets` with an empty
  body (`{}`), meant to check that writes are refused without the operator key.
- **Why it is wrong.** onrender.com subdomains are shared by all Render users, and
  `ai-eval-api` already belonged to someone else. Its health reply has a different
  shape and its other pages are a different web app. The empty POST went to a third
  party's service and returned 200. No project data, key or token was sent.
- **How it was caught.** Reading the replies: the health body was not this API's, and
  `/runs` returned another site's HTML.
- **Rule now.** Identify a deployment by its URL in the Render dashboard, never from
  its name. Then send only reads until its own `/health` matches this service. The
  bot's address had been checked this way: its `/health` matched the local corpus
  checksum.

### W-13 (minor) — Two startup rules of Claude's made `make api` unusable without a `.env` (caught by a test that passed alone and failed in the suite)

- **The setup.** Two review fixes made the API refuse to start in two cases: with a
  blank `EVAL_API_KEY`, and with an `EVAL_TARGET_*` token but no key. Claude also made
  the Makefile export those variables.
- **The flaw.** `make` exports a variable even when it is undefined, as an empty
  string. On a machine without a `.env`, `make api` therefore always refused to
  start, with "EVAL_API_KEY is set but blank".
- **Why it was missed.** The rehearsals started the server directly, not through
  `make`.
- **How it was caught.** A new health test passed on its own but failed under
  `make test`, which carried the empty exported variables.
- **Fix:**
  - the Makefile exports each secret only when it has a value;
  - the startup rule counts only target tokens that are not empty;
  - a test covers empty target variables, and `make api` was run without a `.env`.

### W-14 — Claude's test set dropped qualifications from six expected answers, and its pre-check missed them (caught by the human review)

- **What the AI wrote.** Claude wrote the 45 draft questions. Before the human
  review, it told the owner that each expected answer was supported by a quoted
  handbook line.
- **Why it is wrong.** The quotes supported the facts but not the scope. The
  owner's review found six expected answers that drop a qualification the handbook
  states:
  - **q09:** "usually", and "we'll let you know" for weekend holidays.
  - **q19:** the $2,000 limit applies in the program's first year of
    implementation, not an employee's first year.
  - **q20:** speaker support is limited to two events in that first year and for
    people joining after May.
  - **q24:** the salary rubric covers only the first 10 employees.
  - **q25:** the equity guide alone holds the full answer, including the one-year
    cliff.
  - **q27:** either of two documents fully answers it, but the label required both.
- **How it was caught.** The human review (R-04), with the corrections checked
  against the pinned corpus. Claude's own search had even missed q20's limit.
- **Lesson.** Checking that a quote supports an answer is not checking that the
  answer keeps the quote's conditions. This is the case for mandatory human review
  of LLM-written test cases, and it was found before anything was certified on them.

### W-15 — Claude's warm-up assumed one request waits for a sleeping service (caught by the first live run)

- **What the AI wrote.** The run service woke a sleeping target with a single GET
  and a 120 s timeout. It assumed Render holds the request until the instance is up,
  which is what happened in the local rehearsal.
- **What happened.** In the first run on the reviewed set, from the deployed
  backend, Render answered the warm-up with 502 after 0.55 s. Every query then got
  502 too.
- **Why the design was sound but not enough.** All 180 checks became ERROR and the
  run was not certified. Nothing was mis-scored, but the run was wasted.
- **How it was caught.** Reading the stored warm-up outcome on the run: status 502 in
  0.55 s. A direct request to the bot then took 28 s and returned 200.
- **Fix.** The warm-up retries 5xx answers and connection errors every 5 s, up to the
  120 s budget, and records the number of attempts. Any other reply ends it. There
  are three tests and a mutation.

### W-16 — Claude's warm-up fix (W-15) rested on a wrong diagnosis (caught by the first live CLI run)

- **The diagnosis.** After W-15, Claude concluded that Render answers 502 while a
  sleeping instance boots, so the warm-up only needed to retry until it answered.
- **What the live evidence showed.** The first `ai-eval run` on the deployed service
  found the bot asleep:
  - the backend's warm-up retried 24 times over 118 s, and every answer was 502;
  - one request from Claude's machine then woke the bot in 17 s.

  The backend's own requests, from inside Render, did not wake the bot at all, so
  retrying could never help on its own.
- **Why it was missed.** In the run after W-15 the bot was already awake: Claude's
  diagnostic request had woken it. That run "proved" nothing about cold starts.
- **Fix.** The CLI and the dashboard wake the target from the user's side before
  starting a run. The backend's retry stays: it waits while the bot boots. The CLI's
  wake-up is tested with fakes. The live run afterwards found the bot already awake,
  so a cold wake-up through the CLI has not yet been observed live.
- **Lesson.** A fix is verified only by the condition it targets. Here that condition
  was a sleeping bot, and the verifying run had a warm one.

### W-17 — Claude miscounted the test set in a question put to the owner (caught by Claude before commit)

- **What Claude said.** When asking the owner to choose the refusal threshold, Claude
  described the 45 cases as 37 answerable and 8 unanswerable. It said the old 0.85
  would let the bot answer 6 of the 8 unanswerable questions.
- **The actual set.** 34 answerable and 11 unanswerable: 8 off-topic plus 3 near-miss,
  which are unanswerable too (`data/testsets/README.md`; the runs show 11
  retrieval results as not applicable).
- **How it was caught.** Claude was writing the same count into the policy file's
  comment and checked it against the test set.
- **Effect.** The miss counts the owner chose between were right: 0.95 allows 2
  misses in 45. What was understated is the exposure: up to 2 of the 11 unanswerable
  questions may be answered, not 2 of 8. Claude told the owner, and corrected the
  comment before it was committed.
- **Lesson.** A count put to the owner for a decision is checked against the data,
  not recalled.

### W-18 — Claude's first W-7 fix and classifier plugin passed every test with real gaps (caught by the independent reviewer)

All 332 tests passed and lint was clean. The read-only `independent-reviewer` still found
these, each now fixed with a test:
- **The manifest.** `CORE_VERSION` was left at 0.1.0. The same observations now give
  different intervals, so a manifest could not say which aggregation produced a run.
- **The policy test.** Claude's own policy test still asserted "no borderline gate" for
  the deployed bot. It passed only because its fixture was stored by the old core, so it
  contradicted the new test for the same 45/45.
- **A lost flag.** Dropping zero-width intervals silently lost a borderline flag: a mean
  score of exactly 0.9 against a 0.9 gate.
- **A test passing for the wrong reason.** An existing test passed for two reasons, so
  the small-sample flag could be deleted unnoticed.
- **An incomplete earlier fix (S8, ADR 0009 §6).** Both connectors rejected `NaN` but
  accepted `1e999`. That is valid JSON that overflows to infinity, which PostgreSQL
  then refuses to store, failing the whole run.
- **A silent typo.** A misspelt `sensitive_attribute` key silently switched fairness off.

Then the mutation check found one more gap. Dropping the pin that sets Wilson's upper
bound to exactly 1.0 at 100% survived every test. At n = 45 the formula happens to give
exactly 1.0, but at 600 of the sizes from 1 to 2,000 it gives 0.9999999999999999. At
33/33, an interval that then excludes 1.0 would lose the borderline flag against a
`min: 1.0` gate. Tests at those sizes now catch it.

**Lesson.** A green suite says the tests pass, not that they test the right thing. The
review read the code against the invariants, and the mutation check probed what the
tests could see; the suite alone caught neither.

### W-19 — Independent audit found gaps in behaviours Claude had marked verified

The existing suite, mutation catalog and earlier Claude reviews did not surface
four issues reproduced by the independent Codex audit:

| Finding | What showed the gap | Correction |
|---|---|---|
| Stale approval (AUD-001) | An approval from an old case view applied to the edited row and enabled publication. | Review is conditional on the displayed content digest. The API returns 409 on changes and the dashboard shows both revisions (`338e7b6`, `8c27a99`). |
| Publication race (AUD-002) | Concurrent edit and publish on PostgreSQL could leave a published version with an unreviewed row and a mismatched checksum. | Mutations and publication lock the version row before re-reading cases. The tests cover competing operations and JSONB reply digests (`338e7b6`). |
| Blank non-refusal (AUD-003) | A target returned a blank answer with `refused: false` and could pass. | The RAG connector rejects blank non-refusals. The zero-error gate then fails the release (`b63b71a`). |
| Evidence mutation (AUD-006) | A plugin changed nested case or observation data after hashing, affecting later checks and persisted output. | Each check receives its own copy and canonical observations are normalized at capture. A follow-up test caught and closed a custom-copy aliasing path (`0ba7d38`, `31ad57e`). |

The integrated mutation catalog has 98 entries. The report distinguishes 97
named test failures from one collection/import error.

## Final release owner decisions (29 November 2026)

Codex checked the owner’s same-content review decision against the approved
specification and PostgreSQL lock. The existing digest and lock satisfy it.
Codex updated the v2 policy scope and checksum pins, inspected the preserved
stash, and prepared the local verification and deployment checklist.
Stored run snapshots were preserved.

Final integration at `c032abe` kept this decision and W-19 when resolving
the AI log conflict. The independent reviewer found that the draft form
accepted leading punctuation in a case key even though the API rejects it.
A regression test reproduced the unwanted draft write. The form now checks
the same case-key pattern as the API before making any write. Combined
verification and reused evidence are recorded in the release checklist.

## Consequential prompts

**The nine that mattered most (D-4)**, each with what it changed:

| Prompt | Why it mattered |
|---|---|
| P-1: review the design against the brief | Turned the brief into numbered requirements; found the missing uncertainty requirement (W-1) and the unrepresentable crash (W-2) before any code |
| P-2: scope, then the dataset lifecycle | Fixed the scope (Option A plus a minimal plugin) and built frozen, reviewed test sets; W-3 was found here |
| P-3: "find ~40 docs online" | Chose a real CC0 company handbook over generated documents (ADR 0006) |
| P-4: "use this OpenRouter key, $3 max" | Pinned the model and provider for reproducibility; a failed generation became an ERROR, never a refusal |
| P-5: "where to host", then Render + Neon | The hosting that shaped warm-up, restart recovery and the database requirement |
| P-6: "start phase 3" | Stored runs and the HTTP API; the independent review's blocking findings were fixed with tests |
| P-8: the owner's review in chat | The human review that found six wrong expected answers (W-14), then publishing |
| P-10: "the CLI" | The verdict as an exit code; its first live run exposed the wrong warm-up diagnosis (W-16) |
| P-11: "set thresholds first" | The owner's release policy, and the first certified run |

P-7 and P-9 are kept below as the record.

### P-1 — Review the V1 design and harness plan against the brief, then build the foundation

- **Tool:** Claude Code
- **Prompt:** the assignment PDF plus both design drafts (V1 system design;
  agent-harness plan), pasted without further instruction.
- **AI proposal:** keep the architecture; fix four gaps (uncertainty, connector
  failure representation, core-measured latency, ERROR semantics in aggregates);
  trim the harness from five agents to two; start with the core contracts and a
  fixture plugin.
- **Human review:** *(to fill in: what you accepted, rejected or changed)*
- **Verification:** 70 tests passed; ruff clean. Tests and implementation were
  written in the same pass, not strictly tests-first, so a green run alone
  proved little. To compensate, `scripts/mutation_check.py` injects nine
  deliberate bugs into the core (N/A scored as 0, errors ignored by
  certification, insufficient evidence passing, connector and check exceptions
  escaping, core importing a plugin, mean latency, order-dependent checksum,
  unseeded bootstrap). All nine were caught, each by the test written for that
  rule. Both hooks were exercised: the protect hook blocked writes to a published
  dataset, `.env` and `docs/REQUIREMENTS.md`; the post-edit hook blocked a core
  file that imported `app.plugins`.
- **Issues found:** ruff flagged `(str, Enum)` (switched to `StrEnum`) and two
  long lines. No logic defects surfaced.

### P-2 — Scope decision, then the dataset lifecycle

- **Tool:** Claude Code
- **Prompt:** "Option A + 2nd plugin" (answering Claude's question about the
  brief's scope ambiguity).
- **AI proposal:** record the decision (ADR 0004); pick a classifier slice as
  the second plugin because it is the opposite shape to RAG (run-level metrics,
  no LLM); then build Phase 2: models, review workflow, immutable publication,
  ORM guard, Alembic migration, tests first.
- **Human review:** *(to fill in)*
- **Verification:** lifecycle tests written first and run red (module missing);
  then 21/22 green, exposing W-3; after the fix 100 tests pass, ruff clean,
  15/15 injected bugs caught.
- **Issues found:** W-3 (guard bypass), the Alembic `NameError`.
- **References:** `backend/app/services/datasets.py`,
  `backend/app/persistence/guards.py`, `backend/tests/integration/`,
  `docs/decisions/0004-*.md`, `docs/decisions/0005-review-rules.md`.

### P-3 — "They won't give the data: find ~40 docs online and set up the next part"

- **Tool:** Claude Code (web search, GitHub API, `/implement-feature` project skill)
- **Prompt:** "For data they wont give so find some data online with 40 or so docs
  and setup the next part"
- **AI proposal:** compared Hugging Face policy datasets (Q&A pairs without source
  documents, or metadata only) with open-source handbooks; chose the Clef
  handbook (CC0, 38 policy documents, one coherent company); pinned the commit and
  checksummed every file. Built the Option A slice: demo bot, RAG plugin, 45-question
  draft set. Left LLM generation as a placeholder because no provider or key exists.
- **Human review:** *(to fill in)*
- **Verification:** tests first (all four new test files failed on missing
  modules); then 128 backend + 10 demo-bot tests pass, lint clean, 23/23 injected
  bugs caught. `git diff backend/app/core` is empty: the plugin needed no core
  change. The bot was also started with uvicorn and queried over real HTTP.
- **Issues found:** W-4, W-5; the test-set wording bias (ADR 0006).
- **References:** `backend/app/plugins/rag/`, `applications/rag_demo/`,
  `data/corpus/clef-handbook/`, `data/testsets/`, `docs/decisions/0006-*.md`.

### P-4 — "Use this OpenRouter key, it has $3, use that max"

- **Tool:** Claude Code
- **Prompt:** the user pasted an OpenRouter API key with a $3 limit, answering
  Claude's question about which LLM the RAG bot should use.
- **AI proposal:**
  - **Key handling.** The project hook blocks writing any `*.env` file, so Claude
    kept the key in the macOS keychain rather than work around the hook. The key
    is read only when starting the bot and is not in the repository.
  - **Model choice.** Claude checked the key's limit and the live model catalogue,
    then chose `openai/gpt-4o-mini-2024-07-18` for pinnability (ADR 0007):
    - newer cheap models (Claude Haiku 5.5, GPT-5.4-nano) do not accept a
      temperature through OpenRouter;
    - DeepSeek is served at several quantisations.
  - **The build:** an LLM generator behind the bot's existing `/query` contract,
    with no evaluator change. The model decides refusal. Failures become HTTP 502,
    so the evaluator records ERROR, never a refusal.
- **Human review:** *(to fill in)*
- **Verification:**
  - Tests were written first against a fake OpenRouter server; the new file failed
    on the missing module.
  - Then 128 + 30 tests passed, lint was clean, and the mutation check caught 30/30
    after W-6 was fixed.
  - Live: three smoke queries, then two full 45-question runs. They gave identical
    verdicts, refusal 1.00, p95 2.4–2.7 s, and $0.013 spent in total.
- **Issues found:** W-6, W-7; 7/45 answers reworded between runs despite
  temperature 0 and a seed; the coverage-gate default was chosen after seeing the
  baseline's errors on the same questions (disclosed in ADR 0007).
- **References:** `applications/rag_demo/rag_demo/llm.py`, `app.py`,
  `applications/rag_demo/tests/test_llm_generator.py`, `scripts/run_rag_eval.py`,
  `docs/decisions/0007-llm-generator.md`.

### P-5 — "U tell me where to host", then "Yes, Render + Neon"

- **Tool:** Claude Code
- **Prompt:** the user asked Claude to choose the hosting target (Q-3), then accepted
  the recommendation.
- **AI proposal:**
  - **Hosting:** Render's free plan for the services; Neon's free Postgres, because
    Render's free Postgres is deleted after 30 days. Railway (about $5 a month) was
    offered as the alternative.
  - **Unasked addition: a bearer token on the bot.** Claude added it before writing
    the deploy config, because a public bot holding the OpenRouter key could be
    drained by anyone who found the URL.
  - **How the evaluator sends the token:** by reference, as the name of an
    `EVAL_TARGET_*` variable, so a run config can never point a server secret at an
    attacker's URL.
- **Human review:** *(to fill in)*
- **Verification:**
  - Tests were written first (auth, connector, Blueprint) and failed on the
    missing code.
  - Then 137 + 48 tests passed, lint was clean, and the mutation check caught 34/34,
    including four new auth mutations.
  - Rehearsal of Render's build and start commands in a fresh Python 3.11
    environment:
    - `/query` returned 401 without the token;
    - a full 45-question run through the token matched the earlier scores;
    - neither the token nor the key appeared in any output;
    - cost $0.0077.
- **Deployed (2026-11-28).**
  - The owner created the Render account and the Blueprint, and pasted the bot's
    token into chat; Claude stored it in the keychain.
  - The Blueprint built unchanged. `/query` returned 401 without the token.
  - A full run against the live bot matched the local scores with no errors. p95
    was 3.0 s.
- **Issues found:** W-8, W-9.
- **References:** `render.yaml`, `.python-version`, `docs/DEPLOYMENT.md`,
  `docs/decisions/0008-hosting.md`, `applications/rag_demo/tests/test_api_token.py`,
  `applications/rag_demo/tests/test_render_blueprint.py`,
  `backend/tests/plugins/test_rag_connector.py`.

### P-6 — "yes, please start phase 3 now"

- **Tool:** Claude Code
- **Prompt:** the owner asked Claude to start Phase 3 (run persistence, run service,
  API), from the plan in `docs/TASKS.md`.
- **AI proposal:** Claude chose four defaults, stated them before coding, and
  recorded them in ADR 0009:
  - policies as YAML config rather than a table;
  - in-process background runs, stored all-or-nothing, with restarts marked
    `INTERRUPTED`;
  - an operator key on writes, with open reads;
  - config keys that look like secrets refused.
- **Human review:** *(to fill in)*
- **Verification:**
  - Tests were written first for the run service, the policies and the API, and each
    failed on the missing code.
  - Then the full suite passed, lint was clean, and the mutation check ran with eight
    new mutations (W-10, W-11).
  - An independent reviewer (the project's `independent-reviewer` instructions,
    read-only) found:
    - one issue blocking deployment: a run's final status was not a compare-and-set,
      so a run interrupted by another process could later flip to COMPLETED and exit
      code 0;
    - nine issues to fix:
      - report links broken by case keys like `leave/q01`;
      - a database session held open for the whole background run;
      - open writes possible beside a target token;
      - gaps and false alarms in secret detection;
      - PATCH with `"input": null` crashing with a 500;
      - `check_config` checked only at run time;
      - raw database errors published in `failure_reason`;
      - NaN values from a target;
      - missing tests.

    All were fixed test-first, with ten more mutations (ADR 0009 §6).
  - Final state: `make test` gave 222 + 48 passed, lint clean, mutation check 52/52.
    The end-to-end run on the fixed code gave identical results.
  - End to end, on a scratch SQLite database, with the real RAG plugin and the
    extractive bot:
    - the 45 questions were imported as `GENERATED`/`UNREVIEWED`, and publishing was
      refused until review;
    - review was done in the scratch database by an explicitly labelled smoke-test
      reviewer, not a person;
    - the run gave the same scores and dataset checksum as the script path;
    - the report linked each failure to its observation.
- **Issues found:** W-10, W-11, and the review findings above. Not fixed:
  - leases for overlapping processes;
  - binding each target token to a URL;
  - an immutability guard for stored runs (`docs/TASKS.md`).
- **References:** `backend/app/services/runs.py`, `backend/app/services/policies.py`,
  `backend/app/api/`, `backend/migrations/versions/0002_runs_and_results.py`,
  `docs/decisions/0009-runs-and-api.md`.

### P-7 — "lets go ahead and do that step if we are sure that the rest is properly completed"

- **Tool:** Claude Code
- **Prompt:** the owner asked Claude to deploy the backend with Neon, on the condition
  that the earlier work was complete.
- **AI proposal:**
  - **The condition was answered first, honestly.** The earlier work was not all
    complete. Three items were open, none of them blocking this step:
    - the interval collapse in the core (W-7, waiting for the owner's go-ahead);
    - human review of the 45 questions (the owner's);
    - no independent review yet of the Phase 1–2 core.
  - **This step closed three Phase 3 items that deployment depends on:**
    - a PostgreSQL driver and URL handling, with a PostgreSQL test suite;
    - target tokens bound to their URL (review S3);
    - a warm-up before timing, because a sleeping Render bot takes about a minute
      to wake.

    Then the backend was added to `render.yaml`.
- **Human review:** *(to fill in)*
- **Verification:**
  - Tests were written first, and each failed on the missing code. Then the full
    suite passed and lint was clean.
  - A rehearsal mirrored Render's build and start (fresh Python 3.11 environment,
    `RENDER=true`). It ran the 45 draft questions against the live, sleeping bot,
    approved only in a scratch database by a labelled smoke-test reviewer:
    - the warm-up took 24.6 s, and then there were no errors;
    - the scores matched the earlier deployed-bot runs;
    - the same token pointed at another URL was never sent (180 ERROR results);
    - the token appeared in neither the server log nor the database;
    - cost about $0.008.
  - The mutation check caught 58/58, 6 of them new for this step.
- **PostgreSQL (later the same day).** The owner created the Neon database and
  pasted its connection string into chat. Claude stored it in the keychain.
  - `tests/postgres` passed 9/9 on PostgreSQL 18.7, with no changes needed.
  - No test schema or table was left behind.
- **Deployed (2026-11-28).**
  - `ai-eval-api` is live at https://ai-eval-api-y9jf.onrender.com (not the
    unsuffixed name; see W-12).
  - The first deploy failed as designed, without `DATABASE_URL`. Then the
    migrations ran on Neon.
  - The bot is registered, and the 45 questions are loaded unreviewed.
- **Not verified:** whether `fromService` delivered the bot token. The `/health`
  report of target tokens added for this needs one more deploy.
- **References:** `render.yaml`, `backend/app/persistence/database.py`,
  `backend/app/plugins/rag/connector.py`, `backend/app/services/runs.py`,
  `backend/migrations/versions/0003_warm_up.py`, `backend/tests/postgres/`,
  `docs/DEPLOYMENT.md` §2.

### P-8 — "present what to review to me here itself and I'll review it here only", then the owner's review

- **Tool:** Claude Code
- **Prompt:** the owner asked to review the 45 questions in chat rather than in a UI.
- **AI proposal.** Claude laid out each question with:
  - its expected answer;
  - the handbook sentence that supports it;
  - for the unanswerable ones, a search showing the topic is absent.

  It flagged q27's label for the owner's judgement.
- **Human review:**
  - The owner's reply approved 39 questions and asked for six corrections, each with
    a reason and a link to the handbook source.
  - Claude checked each against the pinned corpus. All six held, including one
    Claude's own search had missed (q20) (W-14).
  - Claude drafted the corrected wording, and the owner approved it with
    "Approve the corrections — reviewer: Avi Sharma".
- **Verification.** Through the deployed API:
  - the six edits were made, and all 45 live questions matched the repo file;
  - 45 approvals were recorded as Avi Sharma;
  - the version was published, and its checksum equals the one computed from the
    repo file;
  - editing a published question was refused with 409.
- **The first run** failed on a hosting effect (W-15). The second gave the real
  result: not certified on latency, with exit code 1.
- **References:** `data/testsets/rag-policy-v1.jsonl`, `data/testsets/README.md`,
  `docs/TASKS.md` (Phase 4).

### P-9 — "The dashboard"

- **Tool:** Claude Code
- **Prompt:** the owner chose the dashboard as the next piece of Phase 5.
- **AI proposal:**
  - **The app:** a React and TypeScript static site with five pages: runs, run
    report, case evidence, datasets, and review.
  - **No rewrite rules:** hash routes, so the static host needs none.
  - **No build-time variables:** the API address defaults to the deployed backend.
  - **Small backend additions:** configurable cross-origin access, and a per-case
    results filter.
  - **Review rules:** rejections need a note, and there is no bulk "approve all".
    Every case is decided individually by a named person (R-04).
- **Human review:** *(to fill in)*
- **Verification:**
  - Tests were written first: 15 frontend tests, including the two-click path from
    report to evidence, and 3 backend tests. Each failed on the missing code.
  - Then 253 + 55 backend and bot tests and 15 frontend tests passed, and the
    typecheck and production build were clean.
  - A browser check against a local API and the free extractive bot, seeded the way
    production was:
    - two clicks led from a run to q23's evidence;
    - the review screen refused an approval without the key and said why, recorded
      one with it, and stopped a rejection without a note;
    - phone width was checked;
    - the only console error was the deliberate 401.
  - The check led to one change: the evidence column now folds its JSON.
- **Not verified:** Render building the static site, and the deployed API's
  cross-origin setting.
- **References:** `frontend/`, `backend/app/api/main.py` (CORS),
  `docs/ARCHITECTURE.md` (Dashboard), `render.yaml`.

### P-10 — "The CLI"

- **Tool:** Claude Code
- **Prompt:** the owner chose the CLI (R-11) as the next piece.
- **AI proposal:**
  - **The command:** `ai-eval run|result`, a client of the HTTP API built on argparse
    and httpx rather than Typer (no new dependency).
  - **Exit codes:** 0 certified; 1 not certified, including a failed or interrupted
    run; 2 when no verdict could be obtained.
  - **A dashboard link:** it prints a link to the run's report.
- **Human review:** *(to fill in)*
- **Verification:**
  - Tests were written first: 19 CLI tests against the real API in process, which
    failed on the missing module.
  - Live on the deployed service:
    - `ai-eval result` on the existing run exited 1, with the gates and q23's cause;
    - the first `ai-eval run` exposed W-16;
    - after the client-side wake-up, `ai-eval run` completed and exited 1 (p95
      3,628 ms).
  - Each live run cost under $0.01.
- **Issues found:** W-16.
- **References:** `backend/app/cli.py`, `backend/tests/cli/test_cli.py`,
  `frontend/src/pages/RunsPage.tsx` (wake-up).

### P-11 — "Set thresholds first"

- **Tool:** Claude Code
- **Prompt:** the owner chose to set the release thresholds (Q-6) before the classifier
  plugin.
- **AI proposal:** Claude put three choices to the owner, each with the measured
  numbers and a recommendation:
  - **p95 latency:** ≤ 5,000 ms, against ≤ 4,000 ms or keeping 2,000 ms;
  - **refusal:** raise to ≥ 0.95, against 1.0 or keeping 0.85;
  - **retrieval:** tighten to just below each measured interval, against keeping the
    old minimums.

  Claude also proposed keeping the old policy, but outside the directory the
  service loads.
- **Human review:** the owner chose each recommendation.
- **Verification:**
  - Tests were written first: 14 failed on the missing policy.
  - The tests use the metrics of deployed run `60a10216`, saved as a fixture. The
    policy certifies that run, and a run just past any one threshold fails.
  - `make test` passed: 284 + 55, with 9 Postgres tests skipped (no database URL
    here).
  - After the push, CI passed and the deployed API served only `rag-release`, with the
    pinned checksum.
  - `ai-eval run` on the deployed service was certified, exit 0: run `dc34a04b`, p95
    3,336 ms, no gate borderline.
- **Issues found:**
  - W-17: Claude's miscount in the refusal question.
  - The old refusal gate of 0.85 would have let 6 of the 11 unanswerable questions be
    answered. It was illustrative, but no one had looked at what it allowed until the
    thresholds were set.
- **References:** `configs/policies/rag-release.yaml`, `docs/decisions/0010-release-policy.md`,
  `backend/tests/integration/test_policies.py`.

### P-12 — "Plugin and Wilson fix"

- **Tool:** Claude Code
- **Prompt:** asked what to finish before an audit, the owner chose the classifier plugin
  and the core fix for W-7, approving the core change.
- **AI proposal:**
  - **The W-7 fix:** Wilson intervals for pass rates, and no zero-width interval
    reported.
  - **The plugin:** the minimal classifier from ADR 0004, plus a per-case accuracy check.
  - **Two commits:** the plugin's own commit shows zero core changes.
- **Human review:** *(to fill in)*
- **Verification:**
  - Tests were written first for both, and each failed on the missing code.
  - The independent reviewer's findings were fixed (W-18).
  - `make test` and the mutation check passed; the results are in the commit messages.
  - Each commit was tested on its own in a temporary checkout: 304, then 305, then 361
    backend tests.
  - The classifier commit (`aa71020`) changes nothing under `backend/app/core`.
  - Deployed: `ai-eval run` gave `494a6424`, certified with refusal 1.000 [0.921,
    1.000] borderline. The manifest records core 0.2.0.
- **Issues found:** W-18.
- **References:** `backend/app/core/aggregation.py`, `backend/app/plugins/classifier/`,
  `docs/decisions/0004-scope-option-a-plus-minimal-plugin.md`.

<!-- Template for new entries

### P-n — <title>

- **Tool:**
- **Objective:**
- **Prompt:** (verbatim or close to it)
- **AI proposal:**
- **Human review:** accepted / rejected / modified, and why
- **Verification:** tests run and their actual result
- **Issues found:**
- **Resolution:**
- **References:** files, commits, tests
-->
