"""Tommy's brain: turns a transcript into actions and a spoken reply.

transcript ─► fast-path rules ─match─► run skill ─► short spoken confirmation
                    │ no match
                    ▼
              LLM with tools ─► streamed reply (+ skill calls)
              (local Gemma via Ollama, or Claude)
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Protocol

from tommy.router import route
from tommy.skills.base import SkillContext, SkillRegistry
from tommy.telemetry.trace import Stage, TurnPath, TurnTrace

log = logging.getLogger(__name__)


class LanguageModel(Protocol):
    """The LLM half of the brain: Claude (tommy/brain/llm.py) or local (tommy/brain/local.py)."""

    def respond(self, text: str, trace: TurnTrace) -> AsyncIterator[str]: ...

    def remember_fast_path(self, user_text: str, reply: str) -> None: ...


class Brain:
    def __init__(
        self, registry: SkillRegistry, ctx: SkillContext, llm: LanguageModel | None = None
    ) -> None:
        self._registry = registry
        self._ctx = ctx
        self._llm = llm

    async def warm_up(self) -> None:
        warm = getattr(self._llm, "warm_up", None)
        if warm is not None:
            await warm()

    async def respond(self, text: str, trace: TurnTrace) -> AsyncIterator[str]:
        match = route(text)
        if match is not None and match.intent in self._registry:
            trace.path = TurnPath.FAST
            trace.mark(Stage.ROUTED)
            log.info("fast path: %s %s", match.intent.value, match.args)
            trace.mark(Stage.ACTION_STARTED)
            result = await self._registry.get(match.intent).run(match.args, self._ctx)
            if self._llm is not None:
                self._llm.remember_fast_path(text, result.speech)
            yield result.speech
            return

        trace.path = TurnPath.LLM
        trace.mark(Stage.ROUTED)
        if self._llm is None:
            yield "I can only do simple commands right now."
            return
        async for chunk in self._llm.respond(text, trace):
            yield chunk
