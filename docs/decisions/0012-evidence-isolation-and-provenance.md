# ADR 0012 — Evidence isolation and build provenance

**Status** Accepted as part of submission hardening

## Evidence integrity (AUD-006)

The core snapshots the run spec and computes the dataset checksum before calling
the connector. Each connector call receives its own case and configuration.
The core captures the connector output as plain JSON data at return, then
supplies each case or run check with an independent deep copy of its context.
Snapshotting prevents custom container copy behavior from creating shared
references. Unserializable output becomes a connector error. A check can modify
nested lists and dictionaries in its copy. Aggregation and storage use the
captured observations. Observation references still point to that evidence.

Checks are trusted, fast, in-process Python code. They must terminate promptly.
`timeout_s` bounds each connector call. A waiting check can hold its run open
indefinitely (AUD-015).

## Build provenance (AUD-008)

The evaluator and demo target expose `build.revision` on `/health`. Each reads
the deployment-provided `RENDER_GIT_COMMIT` and returns `"unknown"` if it is
absent or blank.

The run service records `evaluator_revision` when it claims a run. It obtains
`target_revision` from the configured warm-up endpoint, before timed calls
begin, using an identity-encoded, successful JSON response of at most 64 KiB.
The revision must use 1–64 ASCII letters, digits, periods, underscores or
hyphens. The value `"unknown"` denotes absence. The target reports its own
revision at warm-up, so a deployment during the run can change the build that
serves later calls.

Completed runs carry both fields in the manifest. A `null` value means the
revision was unavailable at execution. A missing field means the historical
run predates this capture. Reports return the stored manifest. Replaying a
historical decision uses its stored evidence, metrics and frozen policy.
Fresh executions against an external model can still differ.
