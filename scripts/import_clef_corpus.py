"""Import the Clef employee handbook (CC0) as the Option A document corpus.

Copies each Markdown document byte-for-byte, gives it a stable doc_id, and
writes a manifest with titles, categories, source URLs pinned to a commit, and
SHA-256 checksums. The source checkout is treated as data: nothing in it runs.

Usage:
    git clone https://github.com/clef/handbook.git <empty-dir>/handbook
    python -I scripts/import_clef_corpus.py <empty-dir>/handbook data/corpus/clef-handbook
"""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_URL = "https://github.com/clef/handbook"
EXCLUDED = {"README.md"}  # an index linking to every page; it would pollute retrieval


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def main(source: Path, target: Path) -> None:
    commit = subprocess.run(["git", "-C", str(source), "rev-parse", "HEAD"], check=True,
                            capture_output=True, text=True).stdout.strip()
    docs_dir = target / "docs"
    docs_dir.mkdir(parents=True, exist_ok=False)

    documents = []
    for path in sorted(source.rglob("*.md")):
        rel = path.relative_to(source)
        if ".git" in rel.parts or rel.name in EXCLUDED:
            continue
        raw = path.read_bytes()
        doc_id = slug(path.stem)
        if any(d["doc_id"] == doc_id for d in documents):
            raise SystemExit(f"duplicate doc_id {doc_id}")
        (docs_dir / f"{doc_id}.md").write_bytes(raw)
        documents.append({
            "doc_id": doc_id,
            "title": path.stem,  # filenames are cleaner titles than first headings
            "category": rel.parts[0] if len(rel.parts) > 1 else "General",
            "source_path": str(rel),
            "source_url": f"{REPO_URL}/blob/{commit}/{rel.as_posix()}".replace(" ", "%20"),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })

    corpus_digest = hashlib.sha256(
        "".join(f"{d['doc_id']}:{d['sha256']}\n" for d in documents).encode()).hexdigest()
    manifest = {
        "name": "clef-handbook",
        "description": "Clef employee handbook: benefits, employment policies, hiring, "
                       "onboarding and operations documents of a real (defunct) company.",
        "source": REPO_URL,
        "commit": commit,
        "license": "CC0-1.0 (public domain dedication)",
        "excluded": sorted(EXCLUDED),
        "document_count": len(documents),
        "corpus_sha256": corpus_digest,
        "documents": documents,
    }
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (target / "LICENSE").write_bytes((source / "LICENSE").read_bytes())
    print(f"imported {len(documents)} documents at {commit[:12]}, "
          f"corpus sha256 {corpus_digest[:12]}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
