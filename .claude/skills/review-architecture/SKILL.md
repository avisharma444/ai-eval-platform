---
name: review-architecture
description: Audit the boundary between the generic evaluation core and application plugins. Use before merging changes to backend/app/core or backend/app/plugins, or when asked whether the core is still pattern-agnostic.
---

# Review the core/plugin boundary

1. Run the enforced checks and quote the result:
   `backend/.venv/bin/pytest backend/tests/architecture -q`
2. Search the core for application vocabulary that the import test cannot catch:
   `grep -rniE "question|chunk|retriev|conversation|turn|predict|label|probab|rag|chat" backend/app/core`
   Every hit must be justified (for example inside a docstring that explains what
   the core does *not* know) or removed.
3. Search the core for branches on plugin identity:
   `grep -rnE "plugin_id ?==|isinstance\(.*(Connector|Check)\)" backend/app/core`
4. For each plugin under `backend/app/plugins/`, confirm it registers through
   `ApplicationPlugin` and that nothing in `app/core` or `app/services` names it.
   The only place plugins are named is the registration list in
   `app/plugins/__init__.py`.
5. Extensibility thought test: write down which files a new plugin (say, an
   image classifier) would add and which existing files it would touch. If the
   answer includes anything under `app/core`, that is a finding.
6. Hand the diff to the `independent-reviewer` agent for the semantic checks
   (N/A handling, ERROR handling, determinism).

Report: checks run with their output, findings with file:line, and a one-line
verdict (boundary intact / boundary violated).
