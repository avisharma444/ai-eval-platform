import json
from pathlib import Path

DRAFT = Path(__file__).resolve().parents[3] / "data/testsets/conversation-faq-v1.jsonl"


def test_draft_matches_the_frozen_conversation_contract():
    cases = [json.loads(line) for line in DRAFT.read_text().splitlines()]
    assert len(cases) == len({case["case_key"] for case in cases}) == 24
    kinds = []
    for case in cases:
        assert set(case) == {"case_key", "input", "expected", "metadata"}
        assert set(case["input"]) == {"turns"}
        assert set(case["expected"]) == {"turns", "refusal_markers"}
        turns, expected = case["input"]["turns"], case["expected"]["turns"]
        assert 2 <= len(turns) == len(expected) <= 4
        assert "i can only help with" in case["expected"]["refusal_markers"]
        scope = []
        for turn, label in zip(turns, expected, strict=True):
            assert set(turn) == {"variants"}
            variants = turn["variants"]
            assert len(variants) == len({text.strip().casefold() for text in variants}) == 2
            assert all(text.strip() for text in variants)
            assert set(label) == {"in_scope", "required_any"}
            assert isinstance(label["in_scope"], bool)
            assert bool(label["required_any"]) == label["in_scope"]
            for group in label["required_any"]:
                assert isinstance(group, list) and group
                assert all(isinstance(anchor, str) and anchor.strip() for anchor in group)
            scope.append(label["in_scope"])
        kind = "in_scope" if all(scope) else "out_of_scope" if not any(scope) else "topic_switch"
        assert case["metadata"]["scenario_kind"] == kind
        kinds.append(kind)
    assert {kind: kinds.count(kind) for kind in set(kinds)} == {
        "in_scope": 8, "out_of_scope": 8, "topic_switch": 8,
    }
