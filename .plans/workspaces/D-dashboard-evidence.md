# Workspace D: dashboard usability and submission evidence

You are one workstream of the audit remediation of `ai-eval-platform`. That project is
a deployed, pattern-agnostic AI evaluation and release-certification service:
- FastAPI backend, React dashboard, CLI;
- RAG plugin as Option A, plus a minimal classifier plugin.

**You work in two phases:**
- **D-early** runs in parallel with workstreams B and C, and touches only files nobody
  else owns.
- **D-late** runs alone, after B and C are merged into the integration branch
  `submission/hardening`.

You start without earlier context. Read these first:
1. `.plans/TASKS.md`: the rules (§1), ownership (§3), contracts (§4) and plan (§5).
   §1 is binding.
2. `.plans/audit-remediation-spec.md`: §1 (D18, D24–D29), §3.7, §3.8, §3.10 and §3.11.
3. `.plans/PROJECT_HANDOFF.md` §5, §10 and §14 (the corrected statuses and the claims
   that no longer hold).
4. `.plans/audit/FINDINGS.md`: AUD-017, AUD-018, AUD-021, AUD-022, AUD-024 and AUD-027.
5. `AGENTS.md` and `CLAUDE.md`.

## Findings and goal

| Finding | What you deliver |
|---|---|
| AUD-027 | Fix the protect-files hook path. Make the mutation runner report collection errors separately |
| AUD-021 | Correct the stale docs: one multi-document case; the warm-up stores a summary; an interrupted run keeps no results |
| AUD-018 | Label p95 as warm, successful-call latency in the dashboard and docs |
| AUD-017 | Document the local same-policy pass and fail (B's test) beside the labelled historical examples |
| AUD-009, AUD-010, AUD-005, AUD-013, AUD-008 (presentation) | Show the policy scope, the subgroup refusal metrics, document-label wording and the build revisions in the dashboard, then document them |
| AUD-022 (facts only) | AI_LOG W-19 and the Codex row; REFLECTION facts. **Never the owner's lines or choices** |
| AUD-024 (preparation) | The demo runbook. The walkthrough itself is the owner's |
| D27 | A recruiter-clarification draft for the owner to send, or not |

## Branch and worktree

- **Worktree:** the coordinator creates `../ai-eval-ws-d` on branch
  `remediation/d-dashboard-evidence`, from A's final commit.
- **Setup:** run `make setup`, then `cd frontend && npm ci`, plus the hygiene in
  `.plans/TASKS.md` §7.2.
- **D-late:** when the coordinator says B and C are merged, rebase onto
  `submission/hardening` only on the coordinator's instruction:
  `git rebase submission/hardening`. Then re-run the verification.

## File ownership

**D-early may edit only these, which overlap no other workstream:**
- `.claude/hooks/protect-files.sh`, `CLAUDE.md`;
- `scripts/mutation_check.py`: **only the runner code below the closing `]` of
  `MUTATIONS`**, never the entries;
- `docs/TASKS.md`: the Phase 4 "3 multi-doc" line, and nothing in Phase 6;
- `docs/ARCHITECTURE.md`: only the warm-up paragraph in "Option A: RAG plugin and demo
  bot";
- `docs/decisions/0008-hosting.md`: the "unfinished cases become ERROR" passage;
- `docs/decisions/0003-agent-harness-scope.md`: one dated factual note only (item 3a);
- `docs/DEPLOYMENT.md`, `docs/OPEN_QUESTIONS.md`;
- new `.plans/recruiter-clarification-draft.md` and `.plans/demo-runbook.md`;
- `.plans/workspaces/notes/D.md`.

**D-late may also edit:**
- `frontend/src/pages/RunReportPage.tsx`, `RunsPage.tsx`, `CaseEvidencePage.tsx`,
  `frontend/src/ui.tsx`;
- `frontend/src/types.ts`: everything except the `Case` and `Review` types, which are
  A's;
- `frontend/src/styles.css`: everything except the review, `changed` and
  `full-content` classes;
- `frontend/src/test/fixtures.ts`: everything except `caseRecord`;
- `frontend/src/test/pages.test.tsx`: everything except the "dataset review (R-04)"
  block;
- `README.md`, `docs/TECHNICAL.md`, `docs/ARCHITECTURE_DIAGRAM.md`;
- `docs/ARCHITECTURE.md`: everything except A's "Dataset lifecycle" section and the
  review row of the API table;
- `docs/ACCEPTANCE_CRITERIA.md`: every row except 43–44;
- `docs/TASKS.md`: Phase 6, except A's Step 1 bullet;
- `AI_LOG.md` and `docs/REFLECTION.md`: **facts only** (below).

**Must remain untouched, in both phases:**
- everything under `backend/`, `applications/`, `configs/` and `data/`;
- `frontend/src/pages/VersionPage.tsx`;
- `docs/REQUIREMENTS.md`;
- `docs/decisions/` other than 0008;
- the ADRs that A, B and C write (0006, 0010, 0011, 0012);
- `.env*`;
- `.plans/audit/**`, `.plans/TASKS.md`, `.plans/workspaces/*.md`, the other workstreams'
  notes;
- `.claude/settings*.json` and `.claude/agents/`.

**Backend changes go through B or C.** If the dashboard needs a field that the C-1 to
C-6 contracts don't provide, write the request in your notes and stop that part.

## Shared contracts you consume

These are `.plans/TASKS.md` §4.
- **C-1:** the review API (A). Already used by `VersionPage`; don't change it.
- **C-3:** `run.policy.scope`, which is `null` for historical runs; also in the report's
  `run` and in `GET /policies`.
- **C-4:** the metric ids `refusal_on_answerable` and `refusal_on_unanswerable`, both
  ungated; `refusal_correctness` is pooled.
- **C-5:** the manifest's `evaluator_revision` and `target_revision`. A missing key
  means "not recorded" (a historical run); `null` means "not reported".
- **C-6:** `/health` `build.revision`, or `"unknown"`.

**D-late reads `.plans/workspaces/notes/{A,B,C}.md`.** That is where the test names, the
wording and the commands for the docs come from.

## Implementation requirements

### D-early

1. **The protect-files hook (AUD-027, D18).** In `.claude/hooks/protect-files.sh`:
   - replace the `*data/datasets/published/*` rule with an explicit list of published
     test-set files, starting with `*data/testsets/rag-policy-v1.jsonl`;
   - update the Bash-command guard's regex to match;
   - update `CLAUDE.md`'s description.

   This is a fix to the project's own file-protection hook, approved in the spec. **Do
   not loosen any other rule in it.** Test it by piping sample hook JSON into the
   script:

   ```bash
   echo '{"tool_name":"Edit","tool_input":{"file_path":"data/testsets/rag-policy-v1.jsonl"}}' | .claude/hooks/protect-files.sh; echo "exit=$?"
   ```

   It must exit 2. A non-published path must exit 0. The `.env` and `REQUIREMENTS.md`
   cases must still exit 2.
2. **The mutation runner (AUD-027).** Below `MUTATIONS`:
   - classify each caught mutation as "caught by a failing test" or "caught by a
     collection or import error". Collection errors show as pytest exit code 2, 4 or 5,
     or as `ERROR collecting` / `error during collection` in the output;
   - print both counts in the summary line;
   - exit 1 if any mutation survived.

   Verify by running the full check in a disposable copy (`.plans/TASKS.md` §7.4).
   **Never run it in place.**
3. **AUD-021 doc corrections:**
   - `docs/TASKS.md` Phase 4 says "3 multi-doc". It is 1 (q23).
   - `docs/ARCHITECTURE.md`'s warm-up paragraph says it "stores every attempt". It
     stores the final status, error, duration and attempt count.
   - In ADR 0008, mark the "unfinished cases become `ERROR`" passage as superseded: an
     interrupted run keeps no results and no decision (ADR 0009).
   - Keep the historical rationale, labelled as historical.
3a. **ADR 0003, a factual note.** Add one dated note to
    `docs/decisions/0003-agent-harness-scope.md`. On 29 November 2026 the owner enabled
    the third-party `jmo-workflow@jmo-skills` plugin project-wide in the committed
    `.claude/settings.json` (commit `6c4d71c`). The remediation spec was produced by
    following that plugin's `interview` skill instructions by hand: the command itself was
    not loaded in that session. Do not edit the settings file, and do not re-argue the
    ADR's decision. Record the fact, and that it differs from the ADR's original "nothing
    installed" stance.
4. **`docs/DEPLOYMENT.md`.** Add a "Releasing the remediation" section describing,
   without executing:
   - the dashboard and API must deploy from the same push, because API 0.2.0 refuses
     the old dashboard's reviews with 428;
   - check `/health` `build.revision` against the pushed commit;
   - register `clef-rag-bot-v2` with the six checks (spec §3.10);
   - one live run under `rag-release` v2;
   - the one-off dataset-description update (spec §3.9), which needs the owner's
     approval.
5. **`docs/OPEN_QUESTIONS.md`.** Under Q-1 and Q-2, note that the recruiter has not
   confirmed, and point to the draft.
6. **`.plans/recruiter-clarification-draft.md`.** A short, polite note for the owner to
   send, or not. It asks whether "core plus one option" is the intended reading (page 1
   says all three in depth; page 2's mandatory deliverable says one option), and whether
   the public CC0 Clef handbook is acceptable in place of the promised corpus.
   - Plain text, no project secrets, nothing sent.
7. **`.plans/demo-runbook.md`** (spec §3.11), as a step list:
   - pre-demo wake-ups;
   - the live two-click path, report → q23 → evidence;
   - q23 traced from the case through the response, its checks, the aggregate and the
     gate;
   - the 45/45 Wilson bound (0.921) and 11/11 (0.741) worked by hand;
   - the stale-review regression shown failing on the old code and passing now;
   - the local same-policy pass and fail, with B's test command;
   - a plugin-only change that could be made live, for example a new ungated check;
   - what is deliberately out of scope, and why.

   D-late fills in the final commands and test names.

### D-late

These run after B and C are integrated.

8. **Run report** (`RunReportPage.tsx`):
   - **Scope:** show "What this certification covers" with `run.policy.scope` beside
     the decision. When it is `null`, show "Not stated (this policy predates scope
     statements)".
   - **Pooled refusal:** label `refusal_correctness` "pooled (answerable +
     unanswerable)", and show the two subgroup metrics with their n and Wilson
     intervals when present.
   - **Latency:** label the latency gate "p95 of successful calls, after the warm-up".
   - **Build revisions:** show the evaluator and target revisions from the manifest:
     "not recorded" when the key is missing, "not reported" when it is `null`.
   - **Generic:** keep it plugin-agnostic. Render unknown metrics as today.
9. **Case evidence** (`CaseEvidencePage.tsx`). The retrieval wording says "from a
   labelled document" rather than implying passage support.
10. **Tests** (`frontend/src/test/pages.test.tsx`, report blocks and fixtures). Cover:
    - the scope shown, and its `null` fallback;
    - the subgroup metrics shown, and the pooled label;
    - the revisions in all three states;
    - the latency label;
    - the two-click R-12 path still works.
11. **Shared docs, built from the A, B and C notes:**
    - **`README.md`:**
      - the scope of "certified";
      - the metrics described as document-label measures, with the 0, 1 and ≥ k rules
        and repeats;
      - the subgroup counts;
      - warm latency;
      - the historical examples labelled with their policy and core versions;
      - the local same-policy pass and fail, with its command (AUD-017);
      - a placeholder line for the Stage 5 live run, filled only after it happens.
    - **`docs/TECHNICAL.md`:** the same, plus the known-limitations list from handoff
      §10.
    - **`docs/ARCHITECTURE.md`:**
      - the RAG metric table;
      - policies v2 and scope;
      - evidence isolation;
      - provenance;
      - the trusted-check assumption (D15).
    - **`docs/ARCHITECTURE_DIAGRAM.md`:** the policy filename. Re-validate the Mermaid
      if you change it.
    - **`docs/ACCEPTANCE_CRITERIA.md`:**
      - restate the rows that handoff §5 corrects;
      - add rows for B's and C's behaviours, with their test names;
      - **set a status only after that evidence has run on the integration head.**
    - **`docs/TASKS.md`** Phase 6: the B, C and D items, with dated verification lines.
12. **`AI_LOG.md`, facts only (D24, D28):**
    - add **W-19**: what the independent Codex audit found in code Claude wrote and had
      marked verified, which the suite, the mutation check and Claude's own reviewer
      missed. That covers the stale approval, the publish race, blank answers and
      evidence mutation. Then how each was fixed, with commit hashes;
    - add Codex (the independent audit) to the Tools table;
    - add `.claude/settings.json`'s committed `jmo-workflow@jmo-skills` plugin entry to
      the "Rules files written for the AI" list, as a fact: enabled project-wide by the
      owner on 29 November 2026, in commit `6c4d71c`;
    - correct stale counts.
    - **Do not** fill any "Human review" line, choose anything, or rewrite the owner's
      words.
13. **`docs/REFLECTION.md`, facts only.** "63 planted bugs" becomes the current mutation
    count from the Stage 4 run, and update the status lines. **Leave §1's three
    candidates and every owner line exactly as they are.**

## Required regression tests

- **D-early:**
  - the hook checks above, run by hand and recorded in your notes;
  - the full mutation run in a disposable copy, with both counts printed and no
    survivors.
- **D-late:**
  - `npm test` covers items 8–10;
  - `npm run build` passes;
  - `make test` stays green. You change no backend code.

## Acceptance criteria

- **The hook protects `data/testsets/rag-policy-v1.jsonl`,** and still protects `.env*`
  and `docs/REQUIREMENTS.md`. `CLAUDE.md` describes it accurately.
- **The mutation output distinguishes collection errors.** No mutation survives.
- **No contradiction remains between the docs and the code** on:
  - the multi-document count;
  - the warm-up storage;
  - interruption handling;
  - the metric semantics;
  - the certification scope;
  - the revisions.
  `/verify-assignment` on the integration head gives no row that contradicts handoff
  §5's corrected statuses.
- **The dashboard** shows the scope, the subgroups, the latency label and the revisions,
  with tests. The two-click path still works.
- **AI_LOG and REFLECTION** change only in facts. The owner's placeholders and the three
  D-5 candidates are untouched.
- **The recruiter draft and the runbook exist** and contain no secrets or private
  details beyond what the repo already holds.

## Local verification

```bash
make test && make lint
```

```bash
make frontend-test
```

Then run the hook checks above, the full mutation check in a disposable copy
(`.plans/TASKS.md` §7.4), and `/verify-assignment` (D-late, on the integration head).

## Commit boundaries

On your branch only. Each commit must pass the suites.
- **D-early:**
  1. **D1, "Harness: the protect-files hook guards the published test set; mutation
     runner reports collection errors (AUD-027)":** the hook, `CLAUDE.md`, the
     mutation runner.
  2. **D2, "Docs: correct the multi-document count, warm-up storage and interruption
     (AUD-021)":** `docs/TASKS.md` (Phase 4 line), the ARCHITECTURE warm-up paragraph,
     ADR 0008, and the ADR 0003 note (item 3a).
  3. **D3, "Docs: release steps, open questions, recruiter draft and demo runbook":**
     `DEPLOYMENT.md`, `OPEN_QUESTIONS.md`, and the two `.plans/` drafts.
- **D-late, after the rebase:**
  4. **D4, "Dashboard: certification scope, refusal subgroups, warm latency and build
     revisions":** the frontend files.
  5. **D5, "Docs: README, technical doc, architecture and acceptance after the
     remediation":** README, TECHNICAL, ARCHITECTURE, ARCHITECTURE_DIAGRAM, ACCEPTANCE,
     `docs/TASKS.md` Phase 6.
  6. **D6, "AI log W-19 and reflection facts":** AI_LOG, REFLECTION, the runbook's final
     commands, and `.plans/workspaces/notes/D.md`.

**Never push or merge.**

## Integration

- **D-early's commits** are rebased with D-late's onto `submission/hardening`.
- **The coordinator merges D last,** then runs Stage 4 (`.plans/TASKS.md` §8, the full
  set).
- **The live-run line in the README** is filled in Stage 5, by the owner or the
  coordinator, after the owner-approved run. Never invent it.

Report:
- the final commit hash;
- the suite summaries;
- the hook and mutation outputs;
- anything left for the owner: OD-2's scope wording, the human-review lines, the D-5
  concept, the demo.

## Stop and ask when

- a hook blocks you;
- the dashboard needs a field the contracts don't provide;
- a doc statement can't be backed by a test or the notes;
- anything would mean writing in the owner's voice.
