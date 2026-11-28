"""Certification policies are configuration (R-10): YAML files in `configs/policies/`.

They are loaded and validated once, when the service starts; a broken or duplicate
file stops startup rather than leaving a gap in the catalogue. A run copies the policy
it is created with, so editing a file later never changes a stored decision. The
policy checksum in every decision shows which version was applied.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from app.core.certification import CertificationPolicy

DEFAULT_POLICY_DIR = Path(__file__).resolve().parents[3] / "configs" / "policies"


class PolicyConfigError(RuntimeError):
    """A policy file is missing, unreadable, invalid or duplicated."""


def load_policies(directory: Path) -> dict[str, CertificationPolicy]:
    if not directory.is_dir():
        raise PolicyConfigError(f"policy directory not found: {directory}")
    policies: dict[str, CertificationPolicy] = {}
    sources: dict[str, str] = {}
    for path in sorted([*directory.glob("*.yaml"), *directory.glob("*.yml")]):
        try:
            policy = CertificationPolicy.model_validate(yaml.safe_load(path.read_text()))
        except (yaml.YAMLError, ValidationError) as exc:
            raise PolicyConfigError(f"invalid policy file {path.name}: {exc}") from None
        if policy.name in policies:
            raise PolicyConfigError(
                f"policy '{policy.name}' is defined twice: {sources[policy.name]} and {path.name}")
        policies[policy.name] = policy
        sources[policy.name] = path.name
    return policies
