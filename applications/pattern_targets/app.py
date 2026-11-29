"""Serve the two demo target applications behind one public web service."""

import os

from assistant_demo.app import MODEL_ALIAS, PROMPT_SHA256, PROMPT_VERSION
from assistant_demo.app import router as assistant_router
from assistant_demo.openrouter import UPSTREAM_MODEL
from credit_demo.app import MODEL_VERSIONS
from credit_demo.app import router as credit_router
from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="Conversational FAQ and German Credit demo targets")
    app.include_router(assistant_router)
    app.include_router(credit_router)

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "build": {"revision": os.getenv("RENDER_GIT_COMMIT", "").strip() or "unknown"},
            "applications": {
                MODEL_ALIAS: "/v1/chat/completions",
                "logistic": "/predict/logistic",
                "forest": "/predict/forest",
            },
            "conversation_model": UPSTREAM_MODEL,
            "conversation_prompt": {"version": PROMPT_VERSION, "sha256": PROMPT_SHA256},
            "conversation_auth": bool(os.getenv("CONVERSATION_API_TOKEN", "").strip()),
            "conversation_provider_configured": bool(os.getenv("OPENROUTER_API_KEY", "").strip()),
            "classifier_models": MODEL_VERSIONS,
        }

    return app
