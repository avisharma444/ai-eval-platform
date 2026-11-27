"""Persistence layer. Importing it installs the published-data immutability guard."""

from app.persistence import guards as _guards  # noqa: F401  (installs the flush guard)
