"""Explicit plugin registry.

Plugins are registered by name in one place (`app/plugins/__init__.py` once real
plugins exist). The registry validates them at registration time so that a
broken plugin fails at startup, not halfway through a run.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.core.contracts import ApplicationPlugin, CaseCheck, Check, Connector, RunCheck
from app.core.enums import Aggregation
from app.core.exceptions import RegistryError

# Metric ids produced by the core itself; plugin checks may not use them.
RESERVED_METRIC_IDS = frozenset({"latency_p50_ms", "latency_p95_ms"})


def _require_attr(obj: object, attr: str, kind: str) -> Any:
    value = getattr(obj, attr, None)
    if not isinstance(value, str) or not value:
        raise RegistryError(f"{kind} {type(obj).__name__} must define a non-empty '{attr}'")
    return value


class PluginRegistry:
    def __init__(self) -> None:
        self._plugins: dict[str, ApplicationPlugin] = {}

    # -- registration -------------------------------------------------------

    def register(self, plugin: ApplicationPlugin) -> None:
        plugin_id = _require_attr(plugin, "id", "plugin")
        _require_attr(plugin, "version", "plugin")
        if plugin_id in self._plugins:
            raise RegistryError(f"plugin '{plugin_id}' is already registered")

        connector_ids: set[str] = set()
        for connector in plugin.connectors():
            if not isinstance(connector, Connector):
                raise RegistryError(f"plugin '{plugin_id}': {connector!r} is not a Connector")
            cid = _require_attr(connector, "id", "connector")
            _require_attr(connector, "version", "connector")
            if cid in connector_ids:
                raise RegistryError(f"plugin '{plugin_id}': duplicate connector id '{cid}'")
            connector_ids.add(cid)
        if not connector_ids:
            raise RegistryError(f"plugin '{plugin_id}' provides no connectors")

        check_ids: set[str] = set()
        for check in plugin.checks():
            if not isinstance(check, (CaseCheck, RunCheck)):
                raise RegistryError(f"plugin '{plugin_id}': {check!r} is not a CaseCheck/RunCheck")
            kid = _require_attr(check, "id", "check")
            _require_attr(check, "version", "check")
            if kid in RESERVED_METRIC_IDS:
                raise RegistryError(f"plugin '{plugin_id}': check id '{kid}' is reserved")
            if kid in check_ids:
                raise RegistryError(f"plugin '{plugin_id}': duplicate check id '{kid}'")
            if isinstance(check, CaseCheck) and not isinstance(
                getattr(check, "aggregation", None), Aggregation
            ):
                raise RegistryError(f"case check '{kid}' must declare an Aggregation")
            check_ids.add(kid)
        if not check_ids:
            raise RegistryError(f"plugin '{plugin_id}' provides no checks")

        self._plugins[plugin_id] = plugin

    # -- lookup -------------------------------------------------------------

    def plugin(self, plugin_id: str) -> ApplicationPlugin:
        try:
            return self._plugins[plugin_id]
        except KeyError:
            raise RegistryError(f"unknown plugin '{plugin_id}'") from None

    def connector(self, plugin_id: str, connector_id: str) -> Connector:
        for connector in self.plugin(plugin_id).connectors():
            if connector.id == connector_id:
                return connector
        raise RegistryError(f"plugin '{plugin_id}' has no connector '{connector_id}'")

    def checks(self, plugin_id: str, check_ids: Sequence[str] | None = None) -> list[Check]:
        """Checks in registration order; a subset if `check_ids` is given."""
        available = list(self.plugin(plugin_id).checks())
        if check_ids is None:
            return available
        if len(set(check_ids)) != len(check_ids):
            raise RegistryError("duplicate check ids requested")
        by_id = {c.id: c for c in available}
        unknown = [cid for cid in check_ids if cid not in by_id]
        if unknown:
            raise RegistryError(f"plugin '{plugin_id}' has no checks {unknown}")
        wanted = set(check_ids)
        return [c for c in available if c.id in wanted]

    def describe(self) -> list[dict[str, Any]]:
        """Plugin catalogue for `GET /plugins`."""
        out = []
        for plugin in self._plugins.values():
            out.append({
                "id": plugin.id,
                "version": plugin.version,
                "name": plugin.name,
                "description": plugin.description,
                "connectors": [{"id": c.id, "version": c.version} for c in plugin.connectors()],
                "checks": [
                    {
                        "id": c.id,
                        "version": c.version,
                        "scope": c.scope.value,
                        "aggregation": c.aggregation.value if isinstance(c, CaseCheck) else None,
                        "description": c.description,
                    }
                    for c in plugin.checks()
                ],
            })
        return out
