from __future__ import annotations

import httpx

from app.core.contracts import ApplicationPlugin, Check, Connector
from app.plugins.conversation.checks import (
    GoalCompletion,
    OverRefusal,
    TtftP50,
    TtftP95,
    UnderRefusal,
)
from app.plugins.conversation.connector import OpenAIChatConnector


class ConversationPlugin(ApplicationPlugin):
    id = "conversation"
    version = "1.0.0"
    name = "Conversation"
    description = "Seeded chats scored for literal goal anchors, scope refusals and streaming TTFT."

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._connector = OpenAIChatConnector(transport=transport)
        self._checks = (GoalCompletion(), OverRefusal(), UnderRefusal(), TtftP50(), TtftP95())

    def connectors(self) -> tuple[Connector, ...]:
        return (self._connector,)

    def checks(self) -> tuple[Check, ...]:
        return self._checks
