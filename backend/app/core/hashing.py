"""Canonical serialisation and content checksums.

Checksums are computed over content only: never over timestamps, database ids
or the order rows happened to come back in.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any

from app.core.contracts import TestCase


def canonical_json(value: Any) -> str:
    """Deterministic JSON: sorted keys, no whitespace, NaN/Infinity rejected."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def sha256_of(value: Any) -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def dataset_checksum(cases: Iterable[TestCase]) -> str:
    """Checksum of a set of cases, independent of their order.

    Raises ValueError on duplicate case ids, which would make a dataset ambiguous.
    """
    dumped = [case.model_dump(mode="json") for case in cases]
    ids = [c["id"] for c in dumped]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ids in dataset")
    return sha256_of(sorted(dumped, key=lambda c: c["id"]))


def derive_seed(seed: int, *parts: str) -> int:
    """Stable sub-seed for a named purpose (never uses Python's randomised hash())."""
    material = ":".join([str(seed), *parts]).encode("utf-8")
    return int.from_bytes(hashlib.sha256(material).digest()[:8], "big")
