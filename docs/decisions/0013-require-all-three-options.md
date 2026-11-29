# 0013 — Implement all three application patterns

**Status:** accepted following StatusNeo HR's clarification, conveyed by the
project owner on 2026-11-30.

The assignment PDF asks for depth across three patterns and also describes a
deployed prototype minimum of one option. ADR 0004 recorded the earlier scope
interpretation. HR has now confirmed that Options A, B and C are all mandatory.
This decision supersedes ADR 0004 for implementation and submission scope.
ADR 0004 remains the historical record of the original release.

Preserve the verified Option A target and release evidence. Add Option B through
a conversation plugin and extend the existing classifier plugin for Option C.
All three share the same evaluator, versioned datasets, certification and
reporting. New test sets go through existing human review and publication.
Host the two new targets together where feasible. See the
[implementation contract](../../.plans/all-three-options-spec.md).
