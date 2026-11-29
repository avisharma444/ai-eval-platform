"""Compare local public metadata and the run manifest using a synthetic deploy revision."""

import argparse
import asyncio
import json
import os
import secrets
from pathlib import Path
from unittest.mock import patch

from app.api.main import create_app
from app.persistence.database import Base, make_engine
from core import run
from fastapi.testclient import TestClient
from rag_demo.app import create_app as create_bot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-baseline", action="store_true")
    args = parser.parse_args()
    revision = secrets.token_hex(20)
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    with patch.dict(
        os.environ, {"RENDER_GIT_COMMIT": revision, "RAG_GENERATOR": "extractive"}, clear=True
    ):
        with TestClient(create_app(engine=engine, policies={})) as api:
            response = api.get("/health")
            response.raise_for_status()
            evaluator_health = response.json()
        with TestClient(create_bot(corpus_dir=Path("data/corpus/clef-handbook"))) as bot:
            response = bot.get("/health")
            response.raise_for_status()
            target_health = response.json()
        result, _ = asyncio.run(run(["downstream"]))
        manifest = result.manifest.model_dump(mode="json")
    surfaces = {
        "evaluator_health": evaluator_health,
        "target_health": target_health,
        "run_manifest": manifest,
    }
    summary = {
        name: {"fields": sorted(body), "fixture_revision_present": revision in json.dumps(body)}
        for name, body in surfaces.items()
    }
    if args.expect_baseline:
        assert all(not value["fixture_revision_present"] for value in summary.values())
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
