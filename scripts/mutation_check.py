"""Inject one deliberate bug at a time, run the suite, restore the file.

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
    # the original (buggy) guard: committed status read from in-memory attribute history,
    # which is empty once the object has been expired, e.g. after a rollback
    ("guard trusts attribute history", "persistence/guards.py",
     "if isinstance(obj, DatasetVersion) and _stored_version_status(session, obj.id) is published:\n"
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
]

survivors = []
for name, filename, old, new in MUTATIONS:
    path = APP / filename
    original = path.read_text()
    assert original.count(old) == 1, f"mutation anchor not unique/found: {name}"
    path.write_text(original.replace(old, new))
    try:
        proc = subprocess.run([str(ROOT / "backend/.venv/bin/python"), "-m", "pytest", "-q", "-x",
                               "-p", "no:cacheprovider"],
                              cwd=ROOT / "backend", capture_output=True, text=True)
    finally:
        path.write_text(original)
    caught = proc.returncode != 0
    first_fail = next((ln for ln in proc.stdout.splitlines() if ln.startswith("FAILED")), "")
    print(f"{'CAUGHT ' if caught else 'MISSED '} {name:36s} {first_fail[:120]}")
    if not caught:
        survivors.append(name)

print(f"\n{len(MUTATIONS) - len(survivors)}/{len(MUTATIONS)} caught; survivors:",
      survivors or "none")
sys.exit(1 if survivors else 0)
