"""Load the document corpus (verifying checksums) and split it into chunks."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path


class CorpusIntegrityError(Exception):
    """A document does not match the checksum in the corpus manifest."""


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    category: str
    text: str


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    text: str


def load_corpus(corpus_dir: Path) -> list[Document]:
    manifest = json.loads((corpus_dir / "manifest.json").read_text())
    documents = []
    for entry in manifest["documents"]:
        raw = (corpus_dir / "docs" / f"{entry['doc_id']}.md").read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise CorpusIntegrityError(
                f"{entry['doc_id']}: content does not match the manifest checksum")
        documents.append(Document(entry["doc_id"], entry["title"], entry["category"],
                                  raw.decode("utf-8")))
    return documents


def corpus_checksum(corpus_dir: Path) -> str:
    return json.loads((corpus_dir / "manifest.json").read_text())["corpus_sha256"]


def clean_markdown(text: str) -> str:
    """Plain text for retrieval: link text without URLs, table cells as 'a — b' lines."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"</td>\s*<td>", " — ", text)
    text = re.sub(r"</tr>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[*_`]+", "", text)
    return "\n".join(" ".join(line.split()) for line in text.splitlines())


def _sections(text: str) -> list[tuple[str, str]]:
    sections, heading, lines = [], "", []
    for line in clean_markdown(text).splitlines():
        if line.startswith("#"):
            if any(ln.strip() for ln in lines):
                sections.append((heading, " ".join(lines)))
            heading, lines = line.lstrip("#").strip(), []
        else:
            lines.append(line)
    if any(ln.strip() for ln in lines):
        sections.append((heading, " ".join(lines)))
    return sections


def chunk_document(doc: Document, max_words: int = 120, overlap: int = 30) -> list[Chunk]:
    """Split by markdown heading, then into windows of at most `max_words` words."""
    if not 0 <= overlap < max_words:
        raise ValueError("overlap must be smaller than max_words")
    chunks: list[Chunk] = []
    step = max_words - overlap
    for heading, body in _sections(doc.text):
        words = body.split()
        for start in range(0, len(words), step):
            window = words[start:start + max_words]
            chunks.append(Chunk(f"{doc.doc_id}#{len(chunks)}", doc.doc_id, doc.title, heading,
                                " ".join(window)))
            if start + max_words >= len(words):
                break
    return chunks
