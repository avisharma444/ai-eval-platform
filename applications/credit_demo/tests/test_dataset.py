import hashlib
import json
from pathlib import Path

import pytest
from credit_demo.dataset import load_source, split_rows, write_test_draft

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT / "source" / "german.data"
DRAFT = PROJECT.parents[1] / "data" / "testsets" / "german-credit-test-v1.jsonl"


def test_split_partitions_the_verified_source_and_preserves_the_class_ratio():
    rows = load_source(SOURCE)
    splits = split_rows(rows)
    ids = [{row.source_row for row in split} for split in splits]
    assert [len(split) for split in splits] == [600, 200, 200]
    assert set.union(*ids) == set(range(1, 1001))
    assert sum(map(len, ids)) == len(set.union(*ids))
    assert [sum(row.label for row in split) for split in splits] == [420, 140, 140]
    assert splits == split_rows(rows)
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == (
        "b21f3d81db8071257d5ff1deaeba1fd4303b62712e6fcc9715c7a86202cb5871"
    )


def test_source_changes_are_refused(tmp_path):
    changed = tmp_path / "german.data"
    changed.write_bytes(SOURCE.read_bytes()[:-1])
    with pytest.raises(ValueError, match="SHA-256"):
        load_source(changed)


def test_draft_is_byte_reproducible_and_maps_each_source_column_exactly(tmp_path):
    _, _, test_rows = split_rows(load_source(SOURCE))
    reproduced = tmp_path / "draft.jsonl"
    write_test_draft(test_rows, reproduced)
    assert reproduced.read_bytes() == DRAFT.read_bytes()

    source_lines = SOURCE.read_text().splitlines()
    draft = [json.loads(line) for line in DRAFT.read_text().splitlines()]
    assert [case["case_key"] for case in draft] == [f"credit-{row.source_row}" for row in test_rows]
    for row, case in zip(test_rows, draft, strict=True):
        source = source_lines[row.source_row - 1].split()
        assert case == {
            "case_key": f"credit-{row.source_row}",
            "input": {"features": {
                "checking_status": source[0],
                "duration_months": int(source[1]),
                "credit_history": source[2],
                "purpose": source[3],
                "credit_amount": int(source[4]),
                "savings_status": source[5],
                "employment_since": source[6],
                "installment_rate": int(source[7]),
                "other_debtors": source[9],
                "residence_since": int(source[10]),
                "property": source[11],
                "other_installment_plans": source[13],
                "housing": source[14],
                "existing_credits": int(source[15]),
                "job": source[16],
                "dependents": int(source[17]),
                "telephone": source[18],
                "foreign_worker": source[19],
            }},
            "expected": {"label": {"1": 1, "2": 0}[source[20]]},
            "metadata": {"age_group": "under_30" if int(source[12]) < 30 else "30_plus"},
        }
