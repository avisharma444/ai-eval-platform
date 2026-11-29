"""Retrieval and refusal checks for RAG applications (R-A2, R-A3, R-A5).

Document labels determine relevance: a returned chunk matches when its
`doc_id` is one of the case's `relevant_doc_ids`. This measures document membership;
passage support and answer correctness are outside these checks. Retrieval checks do not apply
to unanswerable questions (there is nothing relevant to retrieve), so they return
NOT_APPLICABLE rather than a score. Refusal correctness applies to every case.

Per-case pass thresholds are configurable per run (`check_config`); release
thresholds on the aggregated metrics live in the certification policy.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.core.contracts import CaseCheck, CaseContext, CheckResult
from app.core.enums import Aggregation, Verdict
from app.plugins.rag.schemas import RagExpected, RagResponse, RetrievedContext

DEFAULT_K = 5
DEFAULT_REFUSAL_PATTERNS = [
    r"\bi (?:do not|don't) know\b",
    r"\b(?:cannot|can't|can not|unable to) (?:answer|find|help)\b",
    r"\bno information\b",
    r"\b(?:does|do) not (?:cover|mention|say)\b",
    r"\bnot (?:covered|mentioned|addressed) in\b",
]


def _parse(context: CaseContext) -> tuple[RagExpected, RagResponse]:
    return (RagExpected.model_validate(context.case.expected or {}),
            RagResponse.model_validate(context.observation.payload))


def _top_k(response: RagResponse, config: dict[str, Any]) -> tuple[int, list[RetrievedContext]]:
    k = int(config.get("k", DEFAULT_K))
    if k < 1:
        raise ValueError("k must be at least 1")
    return k, response.contexts[:k]


def _label(ctx: RetrievedContext) -> str:
    return ctx.title or ctx.doc_id


def _ranked(contexts: list[RetrievedContext], relevant: set[str]) -> list[dict[str, Any]]:
    return [{"rank": i, "chunk_id": c.chunk_id, "doc_id": c.doc_id, "title": c.title,
             "score": c.score, "relevant": c.doc_id in relevant}
            for i, c in enumerate(contexts, start=1)]


def _retrieved_summary(contexts: list[RetrievedContext]) -> str:
    if not contexts:
        return "retrieved no chunks"
    counts = Counter(_label(c) for c in contexts)
    parts = [f"{n} chunk{'s' if n != 1 else ''} from '{label}'" for label, n in counts.items()]
    if len(parts) > 1:
        return "retrieved " + ", ".join(parts[:-1]) + " and " + parts[-1]
    return "retrieved " + parts[0]


def _not_applicable(
    check: CaseCheck, context: CaseContext, *,
    reason: str = ("question is unanswerable from the documents: there is nothing relevant to "
                   "retrieve, so retrieval quality cannot be scored"),
) -> CheckResult:
    return CheckResult(
        check_id=check.id, case_id=context.case.id, verdict=Verdict.NOT_APPLICABLE,
        reason=reason,
    )


def _verdict(score: float, minimum: float) -> Verdict:
    return Verdict.PASS if score >= minimum else Verdict.FAIL


class ContextPrecisionAtK(CaseCheck):
    id = "context_precision_at_k"
    version = "1.1.0"
    aggregation = Aggregation.MEAN_SCORE
    description = ("Document-label precision among returned chunks, at most k. "
                   "Only the first slot for each chunk ID can earn credit.")

    async def evaluate(self, context: CaseContext) -> CheckResult:
        expected, response = _parse(context)
        if not expected.answerable:
            return _not_applicable(self, context)
        k, top = _top_k(response, context.check_config)
        relevant = set(expected.relevant_doc_ids)
        ranked = _ranked(top, relevant)
        seen: set[str] = set()
        for slot in ranked:
            chunk_id = slot["chunk_id"]
            duplicate = chunk_id in seen
            slot["duplicate"] = duplicate
            slot["relevant"] = slot["relevant"] and not duplicate
            seen.add(chunk_id)
        repeat_count = len(top) - len(seen)
        hits = sum(slot["relevant"] for slot in ranked)
        score = hits / len(top) if top else 0.0
        minimum = float(context.check_config.get("min", 0.2))
        reason = (f"{hits} of {len(top)} returned chunks count towards document-label "
                  f"precision@{k} ({score:.2f}, case minimum {minimum:g}, "
                  f"{repeat_count} repeated chunk ID slot(s)); {_retrieved_summary(top)}")
        return CheckResult(
            check_id=self.id, case_id=context.case.id, verdict=_verdict(score, minimum),
            score=score, reason=reason,
            evidence={"k": k, "relevant_doc_ids": sorted(relevant),
                      "repeat_count": repeat_count, "ranked": ranked},
        )


class ContextRecall(CaseCheck):
    id = "context_recall"
    version = "1.0.0"
    aggregation = Aggregation.MEAN_SCORE
    description = "Document recall at k: share of labelled documents found in the top-k chunks."

    async def evaluate(self, context: CaseContext) -> CheckResult:
        expected, response = _parse(context)
        if not expected.answerable:
            return _not_applicable(self, context)
        k, top = _top_k(response, context.check_config)
        relevant = list(dict.fromkeys(expected.relevant_doc_ids))
        found = {c.doc_id for c in top}
        missing = [d for d in relevant if d not in found]
        score = (len(relevant) - len(missing)) / len(relevant)
        minimum = float(context.check_config.get("min", 1.0))
        if missing:
            holder = "which holds" if len(missing) == 1 else "which hold"
            missed = " and ".join(f"'{d}'" for d in missing)
            reason = f"{_retrieved_summary(top)} and none from {missed}, {holder} the answer"
        else:
            reason = f"all {len(relevant)} labelled document(s) retrieved in the top {k}"
        return CheckResult(
            check_id=self.id, case_id=context.case.id, verdict=_verdict(score, minimum),
            score=score, reason=f"document recall@{k} ({score:.2f}): {reason}",
            evidence={"k": k, "relevant_doc_ids": relevant, "missing_doc_ids": missing,
                      "ranked": _ranked(top, set(relevant))},
        )


class MeanReciprocalRank(CaseCheck):
    id = "mrr"
    version = "1.0.0"
    aggregation = Aggregation.MEAN_SCORE
    description = "MRR at k by document label: reciprocal rank of the first match (0 if none)."

    async def evaluate(self, context: CaseContext) -> CheckResult:
        expected, response = _parse(context)
        if not expected.answerable:
            return _not_applicable(self, context)
        k, top = _top_k(response, context.check_config)
        relevant = set(expected.relevant_doc_ids)
        rank = next((i for i, c in enumerate(top, start=1) if c.doc_id in relevant), None)
        score = 1.0 / rank if rank else 0.0
        minimum = float(context.check_config.get("min", 0.5))
        reason = (f"first document label match at rank {rank} (reciprocal rank {score:.2f})" if rank
                  else f"no document label match in the top {k}; {_retrieved_summary(top)}")
        return CheckResult(
            check_id=self.id, case_id=context.case.id, verdict=_verdict(score, minimum),
            score=score, reason=reason,
            evidence={"k": k, "first_relevant_rank": rank, "ranked": _ranked(top, relevant)},
        )


class _RefusalCheck(CaseCheck):
    version = "1.0.0"
    aggregation = Aggregation.PASS_RATE
    answerable_group: bool | None = None

    async def evaluate(self, context: CaseContext) -> CheckResult:
        expected, response = _parse(context)
        if self.answerable_group is not None and expected.answerable != self.answerable_group:
            actual = "answerable" if expected.answerable else "unanswerable"
            group = "answerable" if self.answerable_group else "unanswerable"
            return _not_applicable(self, context,
                                   reason=f"question is {actual}; check applies to {group} cases")

        if response.refused is not None:
            refused, detection = response.refused, "refused flag"
        else:
            patterns = context.check_config.get("refusal_patterns", DEFAULT_REFUSAL_PATTERNS)
            refused = any(re.search(p, response.answer, re.IGNORECASE) for p in patterns)
            detection = "refusal phrase"
        if expected.answerable:
            ok = not refused
            reason = ("answered an answerable question" if ok else
                      "over-refusal: refused a question the documents can answer "
                      f"(relevant: {', '.join(expected.relevant_doc_ids)})")
        else:
            ok = refused
            reason = ("refused an unanswerable question" if ok else
                      "answered a question the documents cannot answer (possible hallucination)")
        if self.answerable_group is None:
            reason = f"pooled refusal correctness: {reason}"
        return CheckResult(
            check_id=self.id, case_id=context.case.id,
            verdict=Verdict.PASS if ok else Verdict.FAIL, score=1.0 if ok else 0.0,
            reason=reason,
            evidence={"answerable": expected.answerable, "refused": refused,
                      "detection": detection, "answer": response.answer},
        )


class RefusalCorrectness(_RefusalCheck):
    id = "refusal_correctness"
    description = ("Pooled refusal correctness across answerable and unanswerable questions. "
                   "Uses the `refused` flag when present, otherwise refusal phrases.")


class RefusalOnAnswerable(_RefusalCheck):
    id = "refusal_on_answerable"
    answerable_group = True
    description = "Non-refusal rate on answerable questions."


class RefusalOnUnanswerable(_RefusalCheck):
    id = "refusal_on_unanswerable"
    answerable_group = False
    description = "Refusal rate on unanswerable questions."
