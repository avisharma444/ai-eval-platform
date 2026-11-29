"""Inject one deliberate bug at a time, run both test suites, restore the file.

A mutation that leaves every test green means the tests have a blind spot.
Usage: backend/.venv/bin/python scripts/mutation_check.py  (from the repo root)
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
APP = ROOT / "backend/app"

MUTATIONS = [
    # -- core: verdict semantics, isolation, determinism ------------------------
    ("N/A scored as 0 in means", "core/aggregation.py",
     "values = [r.score for r in results\n"
     "                  if r.verdict in (Verdict.PASS, Verdict.FAIL) and r.score is not None]",
     "values = [r.score or 0.0 for r in results]"),
    ("errors ignored by certification", "core/certification.py",
     "if metric.error_rate is not None and metric.error_rate > max_error_rate:",
     "if False:"),
    ("insufficient evidence passes", "core/certification.py",
     "status=GateStatus.INSUFFICIENT_EVIDENCE,", "status=GateStatus.PASS,"),
    ("connector exception escapes", "core/orchestrator.py",
     "except Exception as exc:  # plugin failure -> recorded, never raised",
     "except ZeroDivisionError as exc:"),
    ("check exception escapes", "core/orchestrator.py",
     "    except Exception as exc:\n        return _error(check, case.id,",
     "    except ZeroDivisionError as exc:\n        return _error(check, case.id,"),
    ("core imports a plugin", "core/registry.py",
     "from app.core.enums import Aggregation",
     "from app.core.enums import Aggregation\nimport app.plugins  # noqa"),
    ("mean latency instead of percentile", "core/aggregation.py",
     "value=percentile(samples, q)", "value=sum(samples) / len(samples)"),
    ("checksum depends on case order", "core/hashing.py",
     'sorted(dumped, key=lambda c: c["id"])', "dumped"),
    ("unseeded bootstrap", "core/aggregation.py",
     "rng = random.Random(seed)", "rng = random.Random()"),
    # -- dataset lifecycle: review, immutability, runs ---------------------------
    ("publish ignores unreviewed cases", "services/datasets.py",
     "if unreviewed or rejected:", "if False:"),
    ("edit keeps the old approval", "services/datasets.py",
     "        case.review_status = ReviewStatus.UNREVIEWED\n"
     "        case.reviewed_by = case.reviewed_at = case.review_note = None",
     "        pass"),
    ("service edits published versions", "services/datasets.py",
     "def _draft_only(version: DatasetVersion, action: str) -> None:\n",
     "def _draft_only(version: DatasetVersion, action: str) -> None:\n    return\n"),
    ("drafts can be run", "services/datasets.py",
     "if version.status is not VersionStatus.PUBLISHED or version.checksum is None:",
     "if False:"),
    # review and publication integrity (AUD-001, AUD-002, ADR 0011)
    ("review ignores the content digest", "services/datasets.py",
     "    if content_sha256 != current:\n", "    if False:\n"),
    ("review accepts a missing digest", "services/datasets.py",
     "    if content_sha256 is None or not content_sha256.strip():\n", "    if False:\n"),
    ("stale review hides the current digest", "api/main.py",
     '"content_sha256": exc.current_sha256}', "}"),
    ("draft changes take no version lock", "services/datasets.py",
     ".with_for_update()", ""),
    ("a change trusts a cached draft status", "services/datasets.py",
     ".with_for_update()\n        .execution_options(populate_existing=True)",
     ".with_for_update()"),
    ("publish trusts its session's cached cases", "services/datasets.py",
     "        .order_by(TestCaseRecord.position, TestCaseRecord.case_key)\n"
     "        .execution_options(populate_existing=True)",
     "        .order_by(TestCaseRecord.position, TestCaseRecord.case_key)"),
    ("review trusts its session's cached case", "services/datasets.py",
     "select(TestCaseRecord).where(TestCaseRecord.id == case_id)\n"
     "        .execution_options(populate_existing=True)",
     "select(TestCaseRecord).where(TestCaseRecord.id == case_id)"),
    ("cases accept NaN and infinity", "services/datasets.py",
     "    _require_finite(input=input, expected=expected, metadata=metadata)\n", ""),
    # the original (buggy) guard: committed status read from in-memory attribute history,
    # which is empty once the object has been expired, e.g. after a rollback
    ("guard trusts attribute history", "persistence/guards.py",
     "if isinstance(obj, DatasetVersion) and "
     "_stored_version_status(session, obj.id) is published:\n"
     "            raise ImmutableRecordError(\n"
     '                f"dataset version {obj.number} is published and cannot change")',
     "if isinstance(obj, DatasetVersion) and (lambda h: (h.deleted or h.unchanged or [None])[0])(\n"
     "                inspect(obj).attrs.status.history) is published:\n"
     "            raise ImmutableRecordError(\n"
     '                f"dataset version {obj.number} is published and cannot change")'),
    ("model drifts from migration", "persistence/models.py",
     "    review_note: Mapped[str | None] = mapped_column(Text, default=None)\n",
     "    review_note: Mapped[str | None] = mapped_column(Text, default=None)\n"
     "    drift: Mapped[str | None] = mapped_column(String(10), default=None)\n"),
    # -- RAG plugin and demo bot -------------------------------------------------
    ("unanswerable scored as 0 retrieval", "plugins/rag/checks.py",
     "verdict=Verdict.NOT_APPLICABLE,", "verdict=Verdict.FAIL, score=0.0,"),
    ("recall ignores missing documents", "plugins/rag/checks.py",
     "score = (len(relevant) - len(missing)) / len(relevant)", "score = 1.0"),
    ("precision ignores k", "plugins/rag/checks.py",
     "return k, response.contexts[:k]", "return k, response.contexts"),
    ("refusal check inverted", "plugins/rag/checks.py",
     "            ok = refused\n", "            ok = not refused\n"),
    ("connector skips response validation", "plugins/rag/connector.py",
     "        RagResponse.model_validate(raw)\n", ""),
    ("evaluator imports the demo app", "plugins/rag/plugin.py",
     "from __future__ import annotations\n",
     "from __future__ import annotations\n\nimport rag_demo  # noqa: F401\n"),
    ("bot never refuses", "applications/rag_demo/rag_demo/app.py",
     '"refused": result.refused,', '"refused": False,'),
    ("coverage gate removed", "applications/rag_demo/rag_demo/app.py",
     "elif coverage < min_coverage:", "elif False:"),
    ("coverage gate kept in LLM mode", "applications/rag_demo/rag_demo/app.py",
     'default_gate = "0.5" if generator.mode == "extractive" else "0"', 'default_gate = "0.5"'),
    ("LLM failure reported as a refusal", "applications/rag_demo/rag_demo/app.py",
     "                raise HTTPException(status_code=502,\n"
     '                                    detail=f"answer generation failed: {exc}") from exc',
     '                result = Generation(REFUSAL, True, [], {"error": str(exc)})'),
    ("LLM may fall back to another provider", "applications/rag_demo/rag_demo/llm.py",
     '"allow_fallbacks": False,\n                         "require_parameters": True}',
     '"allow_fallbacks": True,\n                         "require_parameters": True}'),
    ("LLM temperature not pinned", "applications/rag_demo/rag_demo/llm.py",
     '            "temperature": s.temperature,\n', ""),
    ("LLM 'unanswerable' returned as an answer", "applications/rag_demo/rag_demo/llm.py",
     "if not parsed.answerable:", "if False:"),
    ("truncated LLM output accepted", "applications/rag_demo/rag_demo/llm.py",
     'if choice.get("finish_reason") == "length":', "if False:"),
    ("corpus checksum not verified", "applications/rag_demo/rag_demo/corpus.py",
     'if hashlib.sha256(raw).hexdigest() != entry["sha256"]:', "if False:"),
    # -- remediation B: RAG semantics and policy
    ("blank non-refusals accepted", "plugins/rag/schemas.py",
     'if isinstance(answer, str) and not answer.strip() and raw.get("refused") is not True:',
     "if False:"),
    ("conflicting chunk text accepted", "plugins/rag/schemas.py",
     "if text_by_id.setdefault(chunk.chunk_id, chunk.text) != chunk.text:", "if False:"),
    ("repeated chunk IDs get precision credit", "plugins/rag/checks.py",
     '            slot["relevant"] = slot["relevant"] and not duplicate\n', ""),
    ("refusal subgroup includes both groups", "plugins/rag/checks.py",
     "if self.answerable_group is not None and expected.answerable != self.answerable_group:",
     "if False:"),
    ("gate accepts non-finite bounds", "core/certification.py",
     "if value is not None and not math.isfinite(value):", "if False:"),
    ("policy checksum hashes a null scope", "core/certification.py",
     'excluded = {"scope"} if self.scope is None else None', "excluded = None"),
    # -- deployment auth: the public bot's LLM key, the evaluator's secrets --------
    ("bot accepts any token", "applications/rag_demo/rag_demo/app.py",
     '        if scheme.lower() != "bearer" or not hmac.compare_digest(\n'
     "                supplied.strip().encode(), api_token.encode()):",
     "        if False:"),
    ("blank token leaves /query open", "applications/rag_demo/rag_demo/app.py",
     "    if not token.strip():\n", "    if False:\n"),
    ("connector sends any server variable", "plugins/rag/connector.py",
     "or not _AUTH_ENV_NAME.fullmatch(name)", "or False"),
    ("connector drops the auth header", "plugins/rag/connector.py",
     "response = await client.post(url, json=body, headers=headers)",
     "response = await client.post(url, json=body)"),
    # -- runs, persistence and the API (Phase 3) ---------------------------------
    ("restart leaves unfinished runs as they were", "services/runs.py",
     "update(Run).where(Run.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]))",
     "update(Run).where(Run.status.in_([]))"),
    ("a run can execute twice", "services/runs.py",
     "update(Run).where(Run.id == run_id, Run.status == RunStatus.QUEUED)",
     "update(Run).where(Run.id == run_id)"),
    ("run uses the live application config", "services/runs.py",
     "connector_config=run.connector_config, check_ids=run.check_ids,",
     "connector_config=run.application.connector_config, check_ids=run.check_ids,"),
    ("crashed run left looking unfinished", "services/runs.py",
     '        logger.exception("run %s failed", run_id)\n'
     '        _finish_failed(factory, run_id, _public_reason(exc))',
     '        pass'),
    ("secrets accepted in application config", "services/runs.py",
     "    if leaks:\n", "    if False:\n"),
    ("writes open without the operator key", "api/main.py",
     "    key = request.app.state.api_key\n    if key is None:\n",
     "    key = request.app.state.api_key\n    if True:\n"),
    ("report hides errored cases", "api/runs.py",
     "failures = runs.run_results(session, run_id, verdicts=[Verdict.FAIL, Verdict.ERROR])",
     "failures = runs.run_results(session, run_id, verdicts=[Verdict.FAIL])"),
    ("unfinished run exits 0", "api/runs.py",
     "return 1 if run.status in _FINISHED_WITHOUT_DECISION else None",
     "return 0 if run.status in _FINISHED_WITHOUT_DECISION else None"),
    # -- independent review of Phase 3 (AI_LOG P-6) -------------------------------
    ("finishing overwrites an interruption", "services/runs.py",
     "return (update(Run).where(Run.id == run_id, Run.status == RunStatus.RUNNING)",
     "return (update(Run).where(Run.id == run_id)"),
    ("check_config for unselected checks accepted", "services/runs.py",
     "    if unknown:\n", "    if False:\n"),
    ("secret values accepted", "services/runs.py",
     "elif isinstance(config, str) and _looks_like_secret_value(config):",
     "elif False:"),
    ("env references not validated", "services/runs.py",
     "if not (isinstance(value, str) and _ENV_REFERENCE.fullmatch(value)):", "if False:"),
    ("raw exception text published", "services/runs.py",
     'return f"{type(exc).__name__} (details in the server log)"',
     'return f"{type(exc).__name__}: {exc}"'),
    ("case keys unsafe in URLs accepted", "services/datasets.py",
     "    if not _CASE_KEY.fullmatch(case_key):\n", "    if not case_key.strip():\n"),
    ("PATCH null input accepted", "api/datasets.py",
     "if field in self.model_fields_set and getattr(self, field) is None:", "if False:"),
    ("operator key without the bearer scheme", "api/main.py",
     'if scheme.lower() != "bearer" or not hmac.compare_digest(',
     "if not hmac.compare_digest("),
    ("open writes beside a target token", "api/main.py",
     "        if tokens:\n", "        if False:\n"),
    ("non-finite JSON accepted from a target", "plugins/rag/connector.py",
     "raw = json.loads(response.content, parse_constant=_reject_non_finite,\n"
     "                             parse_float=_finite_float)",
     "raw = response.json()"),
    # -- deploying the backend (ADR 0008) -------------------------------------------
    ("target token sent to any URL", "plugins/rag/connector.py",
     "    if not _within(url, allowed):\n", "    if False:\n"),
    ("allowed host matched as a prefix", "plugins/rag/connector.py",
     "target.hostname == prefix.hostname",
     '(target.hostname or "").startswith(prefix.hostname or "")'),
    ("SQLite fallback on Render", "persistence/database.py",
     '    if os.environ.get("RENDER"):\n', "    if False:\n"),
    ("postgres URL left for psycopg2", "persistence/database.py",
     'return "postgresql+psycopg://" + url[len(prefix):]', "return url"),
    ("warm-up skipped", "services/runs.py",
     "        if warmup_url:\n", "        if False:\n"),
    ("warm-up gives up after one server error", "services/runs.py",
     "            if status is not None and status < 500:\n                break",
     "            if True:\n                break"),
    # -- the CLI (R-11) ------------------------------------------------------------
    ("CLI exits 0 whatever the verdict", "cli.py",
     "return exit_code if exit_code in (CERTIFIED, NOT_CERTIFIED) else NO_VERDICT",
     "return CERTIFIED"),
    ("CLI stops waiting while the run is unfinished", "cli.py",
     "        if status not in UNFINISHED:\n            return",
     "        if True:\n            return"),
    ("CLI wakes the target with the API client (and its key)", "cli.py",
     "run_id = _start(client, args, wake_client) if",
     "run_id = _start(client, args, client) if"),
    ("CLI stops waking after one server error", "cli.py",
     "            if status < 500:\n                print(",
     "            if True:\n                print("),
    ("a failed warm-up aborts the run", "services/runs.py",
     "            except httpx.HTTPError as exc:\n"
     "                status, error = None, type(exc).__name__",
     "            except ZeroDivisionError as exc:\n"
     "                status, error = None, type(exc).__name__"),
    # -- honest intervals at the extremes (W-7) ---------------------------------------
    ("pass rate back to the collapsing bootstrap", "core/aggregation.py",
     "interval = wilson_interval(int(sum(values)), len(values))",
     "interval = bootstrap_mean_interval(values, seed=derive_seed(seed, \"metric\", check.id))"),
    ("Wilson upper bound not pinned at 100%", "core/aggregation.py",
     "high=1.0 if successes == n else min(1.0, centre + half)",
     "high=min(1.0, centre + half)"),
    ("identical mean scores reported as certain", "core/aggregation.py",
     "        if _zero_width(interval):\n            interval, low_confidence = None, True",
     "        if False:\n            interval, low_confidence = None, True"),
    ("value on its bound loses borderline", "core/certification.py",
     "metric.interval is None and metric.value in (gate.min, gate.max))", "False)"),
    ("overflowing number accepted (RAG)", "plugins/rag/connector.py",
     "parse_float=_finite_float)", "parse_float=float)"),
    ("run check's point interval passed through", "core/aggregation.py",
     "    if _zero_width(interval):\n        notes.append(",
     "    if False:\n        notes.append("),
    # -- remediation C: evidence isolation and provenance
    ("case check sees canonical evidence", "core/orchestrator.py",
     "result = await check.evaluate(context.model_copy(deep=True))\n",
     "result = await check.evaluate(context)\n"),
    ("run check sees canonical evidence", "core/orchestrator.py",
     "result = await check.evaluate(context.model_copy(deep=True))  # type: ignore[arg-type]",
     "result = await check.evaluate(context)  # type: ignore[arg-type]"),
    ("connector output trusts custom copy hooks", "core/orchestrator.py",
     "encoded = json.dumps((output.payload, output.metadata), allow_nan=False)\n"
     "            payload, metadata = json.loads(encoded)",
     "payload, metadata = deepcopy((output.payload, output.metadata))"),
    ("manifest drops build revisions", "core/orchestrator.py",
     "        evaluator_revision=spec.evaluator_revision,\n"
     "        target_revision=spec.target_revision,\n", ""),
    ("unsafe target revision is accepted", "services/runs.py",
     'revision != "unknown" and _BUILD_REVISION.fullmatch(revision):',
     'revision != "unknown":'),
    # -- classifier plugin -----------------------------------------------------
    ("AUC counts ties as wins", "plugins/classifier/checks.py",
     "mean_rank = (i + 1 + j) / 2", "mean_rank = j"),
    ("AUC over successful calls only", "plugins/classifier/checks.py",
     "        failed = _failed(self.id, context)\n        if failed:\n            return failed\n"
     "        positives, negatives = [], []",
     "        positives, negatives = [], []"),
    ("fairness scored with nothing declared", "plugins/classifier/checks.py",
     "    attribute = config.sensitive_attribute\n    if attribute is None:\n",
     "    attribute = config.sensitive_attribute\n    if False:\n"),
    ("misspelt check config ignored", "plugins/classifier/checks.py",
     'model_config = ConfigDict(extra="forbid", allow_inf_nan=False, hide_input_in_errors=True)',
     'model_config = ConfigDict(extra="ignore", allow_inf_nan=False, hide_input_in_errors=True)'),
    ("groups that print alike merged", "plugins/classifier/checks.py",
     "        if group_types.setdefault(group, type(value)) is not type(value):\n",
     "        if False:\n"),
    ("overflowing number accepted (classifier)", "plugins/classifier/connector.py",
     "parse_float=_finite_float)", "parse_float=float)"),
    ("missing sensitive attribute skipped", "plugins/classifier/checks.py",
     "missing = [case.id for case in context.cases if case.metadata.get(attribute) is None]",
     "missing = []"),
    ("accuracy ignores the configured threshold", "plugins/classifier/checks.py",
     "predicted = 1 if score >= threshold else 0", "predicted = 1 if score >= 0.5 else 0"),
    ("prediction score range unchecked", "plugins/classifier/schemas.py",
     "score: StrictFloat | StrictInt = Field(ge=0, le=1, allow_inf_nan=False)",
     "score: StrictFloat | StrictInt"),
    ("prediction connector ignores unknown config", "plugins/classifier/connector.py",
     '    model_config = ConfigDict(extra="forbid")\n\n    url: str',
     '    model_config = ConfigDict(extra="ignore")\n\n    url: str'),
]

prepared = []
for name, filename, old, new in MUTATIONS:
    path = ROOT / filename if filename.startswith("applications/") else APP / filename
    original = path.read_text()
    assert original.count(old) == 1, f"mutation anchor not unique/found: {name}"
    prepared.append((name, path, original, original.replace(old, new)))

survivors = []
collection_errors = []
runner_errors = []
test_failures = 0
for name, path, original, mutated in prepared:
    path.write_text(mutated)
    try:
        python = str(ROOT / "backend/.venv/bin/python")
        for suite in ("backend", "applications/rag_demo"):
            proc = subprocess.run([python, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
                                  cwd=ROOT / suite, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                break
    finally:
        path.write_text(original)
    output = f"{proc.stdout}\n{proc.stderr}"
    first_fail = next((ln for ln in output.splitlines() if ln.startswith("FAILED")), "")
    if proc.returncode in (2, 4, 5) or any(
        marker in output for marker in ("ERROR collecting", "error during collection")
    ):
        collection_errors.append(name)
        print(f"CAUGHT (collection/import) {name} (pytest exit {proc.returncode})", flush=True)
    elif proc.returncode == 1 and first_fail:
        test_failures += 1
        print(f"CAUGHT (failing test) {name:36s} {first_fail[:120]}", flush=True)
    elif proc.returncode == 0:
        survivors.append(name)
        print(f"MISSED {name}", flush=True)
    else:
        runner_errors.append(name)
        print(f"UNVERIFIED {name} (pytest exit {proc.returncode})", flush=True)

print(f"\n{test_failures + len(collection_errors)}/{len(MUTATIONS)} caught "
      f"({test_failures} by failing tests, {len(collection_errors)} by collection/import errors); "
      f"survivors: {survivors or 'none'}")
if collection_errors:
    print("Collection/import errors:", ", ".join(collection_errors))
if runner_errors:
    print("Runner errors:", ", ".join(runner_errors))
sys.exit(1 if survivors or runner_errors else 0)
