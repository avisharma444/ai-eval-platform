# 0011 — Review and publication integrity

**Status:** accepted (2026-11-29). One related owner decision, OD-1, is still open; see
the end of this record.

**Context.** The independent audit found two defects in the dataset lifecycle
(`.plans/audit/FINDINGS.md`):

- **AUD-001.** A review carried only the case id, the reviewer and the decision. A
  reviewer opened a case, someone edited it (which cleared its review), and the
  approval sent from the old view was then stamped on the edited content. The version
  published.
- **AUD-002.** On PostgreSQL, a publish raced a committed edit. The publisher judged
  and hashed the cases its session had loaded earlier, so a fresh reader then saw a
  PUBLISHED version with an UNREVIEWED case and a stored checksum that did not match
  the stored content. Publication approved and hashed a cached relationship, and no
  lock was shared between draft changes and publication.

Both were reproduced before the fix: the audit's `review.py` returned HTTP 200 for the
stale approval, and `postgres_publication.py` on a local PostgreSQL 16.16 printed
`{"state": "PUBLISHED", "case_review": "UNREVIEWED", "checksums_match": false}`.

**Decision.**

1. **A review names the content it reviewed (owner decision D1).**
   - Every case the API returns has `content_sha256: "sha256:<hex>"`. It is the SHA-256
     of the canonical JSON of `{id, input, expected, metadata}`, which is exactly the
     per-case object `dataset_checksum` hashes. Review metadata is not content.
   - `POST /cases/{id}/review` must send back the digest the reviewer was shown. The
     service recomputes the digest from the stored row and compares the two exactly,
     with the version locked (point 4), before it records anything.
   - **Every reply computes the digest from the stored row.** After a write, the route
     re-reads the case in the same transaction, before the commit, while the version
     lock is still held. So the reply is exactly what the commit makes durable, and no
     other writer can change or delete the row in between. PostgreSQL's JSONB can
     rewrite a number: `1e20` is stored and read back as the integer
     `100000000000000000000`, whose canonical JSON differs. A digest of the request
     body would then never match.
   - **Case content must use finite numbers.** JSON has no NaN or infinity, and the
     digest's JSON form turns them into `null`. A review of `{"x": null}` would then
     also cover `{"x": Infinity}`. Adding or editing such content is refused with 422.
     PostgreSQL refuses them anyway; SQLite would store them.
2. **A missing or blank digest gives 428 Precondition Required (owner decision D2).**
   The refusals come in this order:
   1. an unknown case gives 404;
   2. a published version gives 409;
   3. a missing or blank digest gives 428;
   4. a digest that does not match exactly gives 409.
3. **A stale digest gives 409 and changes nothing (decision D3).** The body is
   `{"detail": ..., "content_sha256": <current digest>}`, so a client can reload and
   show what changed. This holds for APPROVED and REJECTED alike.
4. **One lock protocol for every change and publication (owner decision D4).**
   - Add, edit, delete, review and publish each start by locking the version row with
     `SELECT … FOR UPDATE`. They then re-read from the database whatever they judge,
     with `populate_existing`, and expire the cached `cases` collection. Nothing is
     trusted from what the session loaded before the lock.
   - Publish re-reads the cases under the lock. It checks that the version is still a
     draft and that every case is approved, and it computes the checksum from those same
     rows.
   - The lock lasts until the caller's transaction ends. Each API request is one
     transaction.
   - Under PostgreSQL's READ COMMITTED, the operation that got the lock second sees
     everything the first one committed. So:
     - an edit committed before a publish makes the publish refuse;
     - an edit started during a publish waits, then sees PUBLISHED and is refused;
     - a review that waited for an edit sees the new content and is refused as stale.
   - Every operation takes exactly one lock, always on the version row and always first.
     So these operations cannot deadlock each other.
   - `create_draft` takes no lock. It copies only published cases, which are immutable,
     and the database's one-draft index refuses a second concurrent draft.
5. **The dashboard reloads and shows both versions (owner decision D6).**
   - The review sends the digest of the case on screen.
   - On a 409 or 404 the page reloads the version and says what happened:
     - the case changed: it shows "What you reviewed" beside "Current content";
     - the case was deleted: it says so;
     - the version was published meanwhile: it shows the frozen view.
   - A new click is required, and the reviewer's note is kept.
   - Each case has a "Full content" section that shows exactly what a decision covers,
     with its digest. The case card alone does not show the metadata.
6. **A review binds content, not edit history.** Content edited and then put back is,
   byte for byte, what the reviewer saw, so a review naming its digest applies to it.
   The intermediate edit still cleared the earlier review.

**Why the digest is computed in `services`, not in `core/hashing.py`.**
`app.core.hashing.sha256_of` and `services.datasets.to_core_case` already produce the
exact per-case object the checksum covers. A new core helper would change
`backend/app/core`, which needs a `CORE_VERSION` bump and a core review, and it would
change no behaviour. The core stays unchanged in this step. If a second caller ever
needs the per-case digest, move it into the core then.

**Consequences.**

- **No migration and no schema change.** The digest is computed on read, and the lock
  needs no column.
- **Historical data is untouched:**
  - published versions keep their bytes and checksums (the pinned dataset checksum
    `sha256:21cd360e…0a61` is unchanged);
  - stored runs load and replay as before.
- **Breaking API change, so API 0.2.0.** Every review client must send the digest:
  - the dashboard does, from this change on;
  - an older client gets 428, so the API fails closed rather than recording an
    unbound approval.
  - **Deploy order:** deploy the API and the dashboard together. The old dashboard
    cannot review against API 0.2.0.
- **SQLite has no row locks.** `with_for_update()` renders nothing there:
  - each operation still re-reads what it judges;
  - concurrent requests are not serialised.

  SQLite is for tests and one-person local use. The concurrency guarantee is
  PostgreSQL's, and `tests/postgres` shows it.
- **Cost.** Adding a batch of cases re-reads the version's cases once per added case.
  That is fine for tens to hundreds of cases.
- **`FOR UPDATE`, not `FOR NO KEY UPDATE`.** The lock also briefly blocks inserts that
  reference the version row: a run on it, or a new draft that names it as parent.
  - Such a request waits only for the length of one dataset request. Runs and drafts
    only reference published versions, where every change is refused at once.
  - `FOR NO KEY UPDATE` would serialise the same operations without this, but it would
    also let a case be inserted into the version outside the service without waiting.
  - The stronger lock is kept, as decided (D4).

**Evidence.**
- **The tests,** listed in `docs/ACCEPTANCE_CRITERIA.md` rows 43 and 44:
  - `tests/integration/test_dataset_lifecycle.py` covers the service and the stale
    sessions, on a SQLite file;
  - `tests/api/test_api.py` covers the HTTP contract;
  - `tests/postgres/test_postgres.py` covers three interleavings × four changes, three
    races (a review waiting for an edit, an edit waiting for a review, and a review
    waiting for a delete), and the JSONB round trip;
  - `frontend/src/test/pages.test.tsx` covers the dashboard.
- **Run on a local PostgreSQL 16.16, 2026-11-29:**
  - **the final code:** `tests/postgres` 25 passed;
  - **only the row lock removed,** in a disposable copy: the 11 tests that wait for the
    lock fail;
  - **the base commit's service logic** (`6c4d71c`), given only the new `content_sha256`
    parameter (ignored) and `content_digest` so that the tests can call it: all 16 new
    PostgreSQL tests fail.

**Not covered here:**
- AUD-011: reviewer identity is still a self-declared name.
- AUD-012: a privileged database writer can still change review metadata directly.
- **SQLite cannot show the JSONB difference.** SQLite stores JSON as text and reads it
  back unchanged, so only the skipped-by-default `tests/postgres` JSONB test guards the
  re-read before a reply. The mutation check, which runs on SQLite, cannot.
- **Some edits clear an approval though the stored content is unchanged.** A no-op edit
  is detected by comparing the stored content with the values sent. Re-sending, on
  PostgreSQL, a number JSONB rewrote (`1e20` against the stored integer, or `1` against
  `1.0`) therefore clears the approval. This fails safe, and it predates this change.
- **The comparison view can show identical text.** The dashboard renders JSON with
  JavaScript numbers, so `1` and `1.0`, or two integers above 2^53, look the same.
  "What you reviewed" and "Current content" can then read alike for a real change. The
  refusal still holds, so this fails closed.
- **Two concurrent `create_draft` calls:** the database's one-draft index refuses the
  second, but the client gets 500, not 409. This predates this change.

**Open owner decision OD-1.** A stale decision on **unchanged** content still
overwrites a concurrent decision. For example, an approval sent from an older view
replaces a rejection recorded in the meantime, and the rejection's note is lost. The
digest cannot see this, because the content did not change. Today this is "latest
decision wins", as under AUD-011. The alternative is to bind the review state too: the
request names the status it saw, and a mismatch gives 409. The owner has not chosen. Until
they do, this stays a disclosed limitation.
