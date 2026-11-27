"""Errors raised by the core itself (configuration problems, not plugin failures).

Plugin failures during a run never surface as exceptions: the orchestrator turns
them into ERROR results.
"""


class CoreError(Exception):
    """Base class for evaluation-core errors."""


class RegistryError(CoreError):
    """A plugin, connector or check is missing, duplicated or malformed."""


class RunConfigurationError(CoreError):
    """A run was requested with an invalid configuration and was not started."""


class PolicyError(CoreError):
    """A certification policy is invalid or does not fit the run's metrics."""
