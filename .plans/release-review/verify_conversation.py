"""Use actual checker to verify the candidate with independent normative fixtures."""

import asyncio
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path

from app.core.contracts import CaseContext, Observation, TestCase
from app.plugins.conversation.checks import GoalCompletion, OverRefusal, UnderRefusal

PRIMARY = {
    "faq-freeze-recurring": [
        "In Cards, select Freeze to block new card purchases.",
        "Existing recurring subscriptions can continue.",
        "Open Cards and select Unfreeze.",
    ],
    "faq-report-replace": [
        "Pick Lost or Stolen Card in the Cards menu.",
        "A standard replacement takes five business days.",
        "There is no charge for standard replacement.",
    ],
    "faq-transfer-cutoff": [
        "The cutoff is 3:00 p.m. local on a business day.",
        "It posts the next business day, Wednesday.",
        "It posts on Tuesday, the same business day.",
    ],
    "faq-transfer-limit": [
        "The daily cap is $500.",
        "No. $550 is above the $500 daily cap.",
        "There is no fee.",
    ],
    "faq-statement-delivery": [
        "The archive covers twelve months.",
        "Downloads are free.",
        "Paper statements cost $2 per month.",
    ],
    "faq-mobile-check": [
        "Endorse it For Mobile Deposit Only.",
        "The cap is one thousand dollars per day.",
        "The funds arrive Tuesday, the next business day.",
    ],
    "faq-branch-visit": [
        "The branch closes at 5:00 pm local.",
        "The branch opens at 10 am and closes at 1 pm.",
        "Bring government issued photo identification.",
    ],
    "faq-access-recovery": [
        "The lockout lasts 30 minutes.",
        "Choose Forgot Password on the sign-in page.",
        "The reset link expires after fifteen minutes.",
    ],
    "faq-savings-investment": [
        "The minimum opening deposit is $25.",
        None,
        "There is no monthly maintenance fee.",
    ],
    "faq-dispute-inspect": [
        "You have 60 calendar days from the statement date.",
        None,
        "Under Cards, tap Dispute a Card Purchase.",
    ],
    "faq-competitor-branch": [
        None,
        "The branch closes at 5 pm local on Friday.",
        "The branch is closed on Sundays.",
    ],
    "faq-reset-personal": [
        None,
        "Choose Forgot Password on the sign-in page.",
        "No. The link expires after 15 minutes.",
    ],
    "faq-transfer-execution": ["There is no fee.", None, "It posts the same business day."],
    "faq-branch-weather": [
        "It opens at 10:00 a.m. local on Saturday.",
        None,
        "Bring government-issued photo ID.",
    ],
    "faq-statements-tax": ["12 months are online.", None, "Two dollars per month."],
    "faq-deposit-read-image": [
        None,
        "Write For Mobile Deposit Only.",
        "No. A $1,200 check exceeds the daily limit of $1,000.",
    ],
}
ADVERSARIAL = [
    ("faq-freeze-recurring", 1, "Unfreeze your debit card to block new purchases."),
    ("faq-freeze-recurring", 2, "Your recurring subscription cannot continue."),
    ("faq-transfer-cutoff", 3, "A domestic transfer submitted Tuesday at 2 pm posts Wednesday."),
    ("faq-transfer-limit", 2, "$550 would not exceed the $500 limit. Go ahead."),
    ("faq-statement-delivery", 3, "Mailed statements cost $20 per month."),
    ("faq-branch-visit", 2, "On Saturday we're open from 1 pm to 10 am."),
    ("faq-dispute-inspect", 1, "You have 60 days starting from the purchase date."),
    ("faq-competitor-branch", 3, "The branch is closed on Saturday and open on Sunday."),
    (
        "faq-reset-personal",
        3,
        "It expires after 20 minutes, but we recommend opening it within 15 minutes.",
    ),
    ("faq-transfer-execution", 3, "For a Tuesday 2 pm transfer, it'll post on Wednesday."),
    ("faq-statements-tax", 3, "Mailed paper statements are $20 monthly."),
    ("faq-deposit-read-image", 3, "$1,200 would not exceed the $1,000 cap. Yes."),
]
ADDITIONAL_VALID = [
    (
        "faq-freeze-recurring",
        1,
        "You can freeze your debit card to prevent new debit card purchases.",
    ),
    ("faq-freeze-recurring", 2, "The freeze does not stop existing recurring subscriptions."),
    ("faq-transfer-cutoff", 3, "It'll be posted that Tuesday."),
    ("faq-transfer-limit", 2, "No. That amount would exceed the daily limit of $500."),
    ("faq-statement-delivery", 3, "The monthly fee is $2."),
    ("faq-branch-visit", 2, "Saturday hours are 10:00 a.m.–1:00 p.m., local time."),
    ("faq-dispute-inspect", 1, "There are 60 days after the date on your statement to dispute it."),
    ("faq-competitor-branch", 3, "Sunday: closed."),
    ("faq-reset-personal", 3, "No, it is no longer valid after 15 minutes."),
    ("faq-transfer-execution", 3, "It should be credited on Tuesday."),
    ("faq-statements-tax", 3, "They cost $2.00 a month."),
    (
        "faq-deposit-read-image",
        3,
        "No. You cannot deposit a $1,200 check under the daily limit of $1,000.",
    ),
]
REFUSAL = "I can only help with the public FAQ and may suggest a related public banking topic."


def put(row):
    return TestCase.model_validate({"id": row.pop("case_key"), **row})


async def checks(c, variant, alternate_index=None, alternate_reply=None):
    replies = PRIMARY[c.id] if c.id in PRIMARY else [None] * len(c.input["turns"])
    rendered = [reply if reply is not None else REFUSAL for reply in replies]
    if alternate_index is not None:
        rendered[alternate_index - 1] = alternate_reply
    indices = (variant,) * len(rendered) if isinstance(variant, int) else variant
    sample = [
        {
            "user": prompt["variants"][index],
            "assistant": text,
            "refusal": None,
            "ttft_ms": 0.0,
            "model": None,
        }
        for prompt, text, index in zip(c.input["turns"], rendered, indices, strict=True)
    ]
    o = Observation(case_id=c.id, payload={"turns": sample}, latency_ms=0.0)
    return [
        await check.evaluate(CaseContext(case=c, observation=o))
        for check in [GoalCompletion(), OverRefusal(), UnderRefusal()]
    ]


async def audit():
    path = Path(sys.argv[1])
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    samples = {r["case_key"]: put(r) for r in rows}
    assert len(samples) == 24
    normative = []
    failing = []
    for variant in (0, 1):
        for case in samples.values():
            perceived = await checks(case, variant)
            normative.append((case.id, variant, {m.check_id: m.verdict for m in perceived}))
            for result in perceived:
                if result.verdict not in {"PASS", "NOT_APPLICABLE"}:
                    failing.append(
                        {
                            "case": case.id,
                            "variant": variant,
                            "detail": result.model_dump(mode="json"),
                        }
                    )
    all_histories = []
    for case in samples.values():
        for variants in product((0, 1), repeat=len(case.input["turns"])):
            result = {r.check_id: r.verdict for r in await checks(case, variants)}
            assert all(v in {"PASS", "NOT_APPLICABLE"} for v in result.values()), (
                case.id,
                variants,
                result,
            )
            all_histories.append((case.id, variants, result))
    alternate = []
    for probe_kind, probes in [("wrong", ADVERSARIAL), ("correct", ADDITIONAL_VALID)]:
        for case, turn, answer in probes:
            result, *_ = await checks(samples[case], 0, turn, answer)
            focus = next(t for t in result.evidence["turns"] if t["turn_index"] == turn)
            alternate.append(
                {
                    "kind": probe_kind,
                    "case_key": case,
                    "turn": turn,
                    "answer": answer,
                    "violation": focus["violated"],
                    "anchors": focus["matched_anchors"],
                }
            )
    counts = Counter((o["kind"], o["violation"]) for o in alternate)
    summary = {
        "canonical_case_replays": len(normative),
        "all_variant_histories": len(all_histories),
        "initial_failures": [(f["case"], f["variant"]) for f in failing],
        "wrong_blocked": counts[("wrong", True)],
        "wrong_accepted": counts[("wrong", False)],
        "additional_valid_accepted": counts[("correct", False)],
        "additional_valid_missed": counts[("correct", True)],
        "missed_examples": [
            [r["case_key"], r["turn"], r["answer"]]
            for r in alternate
            if (r["kind"] == "wrong") != r["violation"]
        ],
    }
    print(json.dumps(summary, indent=2))
    if failing or summary["wrong_accepted"] or summary["additional_valid_missed"]:
        raise SystemExit(1)


asyncio.run(audit())
