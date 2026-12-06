"""Entry point: `uv run agent-b` starts agent B on PORT (default 8001)."""

import os
from collections.abc import Mapping

import uvicorn
from fastapi import FastAPI

from agent_b.app import create_app
from agent_b.config import Settings
from agent_b.model import OpenAIRefundModel


def create_app_from_env(env: Mapping[str, str]) -> FastAPI:
    settings = Settings.from_env(env)
    model = OpenAIRefundModel(settings.ollama_base_url, settings.model_name)
    return create_app(settings, model)


def run() -> None:
    settings = Settings.from_env(os.environ)
    uvicorn.run(create_app_from_env(os.environ), host="127.0.0.1", port=settings.port)
