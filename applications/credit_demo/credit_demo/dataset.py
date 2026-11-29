"""Offline parser and split for the symbolic UCI source."""

import argparse
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

from sklearn.model_selection import train_test_split

from credit_demo.schemas import CreditFeatures

SOURCE_SHA256 = "b21f3d81db8071257d5ff1deaeba1fd4303b62712e6fcc9715c7a86202cb5871"
SEED = 42
NUMERIC_FIELDS = (
    "duration_months",
    "credit_amount",
    "installment_rate",
    "residence_since",
    "existing_credits",
    "dependents",
)
# UCI symbolic columns 9 and 13 contain status/sex and age. Column 21 is the label.
EXCLUDED_FEATURE_COLUMNS = (8, 12)


@dataclass(frozen=True)
class SourceRow:
    source_row: int
    features: CreditFeatures
    label: int
    age_group: Literal["under_30", "30_plus"]


def load_source(path: Path) -> list[SourceRow]:
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError(f"{path} does not match the official german.data SHA-256")
    rows = []
    for row_id, line in enumerate(raw.decode("ascii").splitlines(), 1):
        tokens = line.split()
        feature_values = [
            value for index, value in enumerate(tokens[:-1])
            if index not in EXCLUDED_FEATURE_COLUMNS
        ]
        features = CreditFeatures.model_validate({
            name: int(value) if name in NUMERIC_FIELDS else value
            for name, value in zip(CreditFeatures.model_fields, feature_values, strict=True)
        })
        rows.append(SourceRow(
            source_row=row_id,
            features=features,
            label={"1": 1, "2": 0}[tokens[-1]],
            age_group="under_30" if int(tokens[12]) < 30 else "30_plus",
        ))
    return rows


def split_rows(rows: list[SourceRow]) -> tuple[list[SourceRow], list[SourceRow], list[SourceRow]]:
    train, held_out = train_test_split(
        rows, test_size=0.4, stratify=[row.label for row in rows], random_state=SEED,
    )
    validation, test = train_test_split(
        held_out, test_size=0.5, stratify=[row.label for row in held_out], random_state=SEED,
    )
    for split in (train, validation, test):
        split.sort(key=lambda row: row.source_row)
    return train, validation, test


def test_draft_bytes(rows: list[SourceRow]) -> bytes:
    lines = []
    for row in rows:
        case = {
            "case_key": f"credit-{row.source_row}",
            "input": {"features": row.features.model_dump()},
            "expected": {"label": row.label},
            "metadata": {"age_group": row.age_group},
        }
        lines.append(json.dumps(case, sort_keys=True, separators=(",", ":")) + "\n")
    return "".join(lines).encode("utf-8")


def write_test_draft(rows: list[SourceRow], output: Path) -> None:
    output.write_bytes(test_draft_bytes(rows))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build an unreviewed German Credit JSONL draft.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    _, _, test = split_rows(load_source(args.source))
    write_test_draft(test, args.output)


if __name__ == "__main__":
    main()
