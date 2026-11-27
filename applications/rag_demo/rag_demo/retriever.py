"""Deterministic BM25 retrieval (no randomness, ties broken by chunk id)."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

from rag_demo.corpus import Chunk

STOPWORDS = frozenset([
    "a", "about", "after", "all", "also", "am", "an", "and", "any", "are", "as", "at", "be",
    "been", "before", "being", "both", "but", "by", "can", "could", "did", "do", "does",
    "doing", "during", "each", "for", "from", "get", "gets", "got", "had", "has", "have",
    "having", "he", "her", "here", "hers", "him", "his", "how", "i", "if", "in", "into",
    "is", "it", "its", "itself", "just", "many", "me", "more", "most", "much", "my", "of",
    "off", "on", "once", "only", "or", "other", "our", "ours", "out", "over", "own", "same",
    "she", "should", "so", "some", "such", "than", "that", "the", "their", "theirs", "them",
    "then", "there", "these", "they", "this", "those", "through", "to", "too", "under",
    "until", "up", "very", "was", "we", "were", "what", "when", "where", "which", "while",
    "who", "whom", "why", "will", "with", "would", "you", "your", "yours",
])


def _stem(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", text.lower())
            if len(t) > 1 and t not in STOPWORDS]


def _index_text(chunk: Chunk) -> str:
    return f"{chunk.title} {chunk.heading} {chunk.text}"


class Bm25Retriever:
    def __init__(self, chunks: Sequence[Chunk], k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = list(chunks)
        self.k1, self.b = k1, b
        tokens = [tokenize(_index_text(c)) for c in self.chunks]
        self._tf = [Counter(t) for t in tokens]
        self._len = [len(t) for t in tokens]
        self._avg_len = sum(self._len) / len(self._len)
        df = Counter(term for t in tokens for term in set(t))
        self._n = len(self.chunks)
        self._idf = {term: self._idf_for(count) for term, count in df.items()}

    def _idf_for(self, doc_freq: int) -> float:
        return math.log(1 + (self._n - doc_freq + 0.5) / (doc_freq + 0.5))

    def idf(self, term: str) -> float:
        """IDF of a term; a term absent from the corpus gets the maximum weight."""
        return self._idf.get(term, self._idf_for(0))

    def search(self, query: str, k: int) -> list[tuple[Chunk, float]]:
        terms = list(dict.fromkeys(tokenize(query)))
        scores = []
        for i in range(self._n):
            tf, length, score = self._tf[i], self._len[i], 0.0
            for term in terms:
                f = tf.get(term, 0)
                if f:
                    norm = f + self.k1 * (1 - self.b + self.b * length / self._avg_len)
                    score += self.idf(term) * f * (self.k1 + 1) / norm
            scores.append(score)
        order = sorted(range(self._n), key=lambda i: (-scores[i], self.chunks[i].chunk_id))
        return [(self.chunks[i], round(scores[i], 6)) for i in order[:k]]

    def coverage(self, query: str, chunk: Chunk) -> float:
        """IDF-weighted share of the query's terms that occur in the chunk (0..1)."""
        terms = list(dict.fromkeys(tokenize(query)))
        if not terms:
            return 0.0
        present = set(tokenize(_index_text(chunk)))
        total = sum(self.idf(t) for t in terms)
        return sum(self.idf(t) for t in terms if t in present) / total
