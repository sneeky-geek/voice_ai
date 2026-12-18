"""Tommy's brain: turns a transcript into actions and a spoken reply.

transcript ─► fast-path rules ─match─► run skill ─► short spoken confirmation
                    │ no match
                    ▼
              LLM with tools ─► streamed reply (+ skill calls)
              (local Gemma via Ollama, or Claude)
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from tommy.conversation import is_acknowledgement
from tommy.intents import Intent
from tommy.router import route_all
from tommy.skills.base import SkillCall, SkillContext, SkillRegistry
from tommy.skills.notes import take_point
from tommy.telemetry.trace import Stage, TurnPath, TurnTrace

log = logging.getLogger(__name__)


class LanguageModel(Protocol):
    """The LLM half of the brain: Claude (tommy/brain/llm.py) or local (tommy/brain/local.py)."""

    def respond(self, text: str, trace: TurnTrace) -> AsyncIterator[str]: ...

    def remember_fast_path(
        self, user_text: str, reply: str, calls: Sequence[SkillCall] = ()
    ) -> None: ...


class Brain:
    def __init__(
        self, registry: SkillRegistry, ctx: SkillContext, llm: LanguageModel | None = None
    ) -> None:
        self._registry = registry
        self._ctx = ctx
        self._llm = llm
        self._asked = False  # Tommy's last reply was a question

    async def warm_up(self) -> None:
        warm = getattr(self._llm, "warm_up", None)
        if warm is not None:
            await warm()

    async def respond(self, text: str, trace: TurnTrace) -> AsyncIterator[str]:
        asked, self._asked = self._asked, False
        reply = ""
        async for chunk in self._respond(text, trace, asked):
            reply += chunk
            yield chunk
        self._asked = reply.rstrip().endswith("?")

    async def _respond(self, text: str, trace: TurnTrace, asked: bool) -> AsyncIterator[str]:
        """``asked``: the user may be answering Tommy's question, so "yes" means something."""
        self._ctx.heard = text
        point = take_point(text, self._ctx)
        if point is not None:  # dictating notes: no model, and no reply until "done"
            trace.path = TurnPath.FAST
            trace.mark(Stage.ROUTED)
            if point:  # "Saved 3 points.": the model should know, for "read those back"
                if self._llm is not None:
                    self._llm.remember_fast_path(text, point)
                yield point
            return

        if not asked and is_acknowledgement(text):
            # "Okay", "cool": nothing to do. A small model would redo its last action.
            trace.path = TurnPath.FAST
            trace.mark(Stage.ROUTED)
            return

        routes = route_all(text)
        if asked and routes and routes[0].intent is Intent.CONFIRM:
            routes = None  # "yes please": only the LLM knows what to
        if routes and all(r.intent in self._registry for r in routes):
            trace.path = TurnPath.FAST
            trace.mark(Stage.ROUTED)
            trace.mark(Stage.ACTION_STARTED)
            spoken = []
            before = len(self._ctx.calls)
            for r in routes:
                log.info("fast path: %s %s", r.intent.value, r.args)
                result = await self._registry.get(r.intent).run(r.args, self._ctx)
                spoken.append(result.speech)
            speech = " ".join(spoken)
            if self._llm is not None:
                self._llm.remember_fast_path(text, speech, self._ctx.calls[before:])
            yield speech
            return

        trace.path = TurnPath.LLM
        trace.mark(Stage.ROUTED)
        if self._llm is None:
            yield "I can only do simple commands right now."
            return
        async for chunk in self._llm.respond(text, trace):
            yield chunk
