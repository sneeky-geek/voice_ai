"""Skill framework: one typed definition per capability, shared by the router and Claude.

A Skill has:
- an Intent (from tommy/intents.py) and therefore a permission tier,
- a pydantic model describing its arguments (validated before anything runs),
- an async handler that performs the action and returns what Tommy should say.

The same Skill becomes a Claude tool (``tool_param``) with a strict JSON schema, so the
fast path and the LLM path can never disagree about names or arguments.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Coroutine, Iterable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from tommy.intents import NOT_LOGGED, Intent, Tier, tier_of
from tommy.notes import NoteStore
from tommy.timers import Timers

log = logging.getLogger(__name__)


class SkillArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(SkillArgs):
    pass


@dataclass(frozen=True)
class SkillResult:
    speech: str  # what Tommy says
    ok: bool = True
    detail: str = ""  # extra facts for Claude (not spoken)


@dataclass(frozen=True)
class SkillCall:
    intent: Intent
    args: dict[str, Any]


@dataclass
class TakingNotes:
    """ "Take notes" is on. It lapses when the user goes quiet, so a command given much
    later isn't written down as a point."""

    count: int = 0
    last: float = field(default_factory=time.monotonic)
    LAPSES_AFTER_S = 90.0

    @property
    def active(self) -> bool:
        return time.monotonic() - self.last < self.LAPSES_AFTER_S


@dataclass
class SkillContext:
    """What a skill may use besides its arguments."""

    # Speak something later (e.g. when a timer finishes). None in tests/evals.
    announce: Callable[[str], None] | None = None
    # Evals: record calls instead of acting.
    dry_run: bool = False
    calls: list[SkillCall] = field(default_factory=list)
    # What the user said this turn, word for word. Notes are saved from this.
    heard: str = ""
    # In memory unless the app gives a file, so tests and evals can't touch real notes.
    notes: NoteStore = field(default_factory=NoteStore)
    taking_notes: TakingNotes | None = None
    last_added: tuple[str, str] | None = None  # ("note" | "reminder", text), for "delete that"
    background: set[asyncio.Task[None]] = field(default_factory=set)
    timers: Timers = field(default_factory=Timers)
    # What Spotify is doing, e.g. "playing Blinding Lights by The Weeknd" (live app only).
    now_playing: str = ""

    def in_background(self, work: Coroutine[Any, Any, None], if_it_fails: str) -> None:
        """Do slow work after answering. Tommy speaks up if it fails."""

        async def guarded() -> None:
            try:
                await work
            except Exception:
                log.exception("background work failed")
                if self.announce:
                    self.announce(if_it_fails)

        task = asyncio.create_task(guarded())
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    async def finish_background(self, timeout: float = 10.0) -> None:
        if self.background:
            await asyncio.wait(self.background, timeout=timeout)


Handler = Callable[[Any, SkillContext], Awaitable[SkillResult]]

# Keys the strict tool schema does not support; pydantic still enforces them locally.
_UNSUPPORTED = {"title", "default", "minimum", "maximum", "exclusiveMinimum",
                "exclusiveMaximum", "minLength", "maxLength", "multipleOf"}  # fmt: skip


def _clean_schema(node: Any) -> Any:
    if isinstance(node, dict):
        out = {k: _clean_schema(v) for k, v in node.items() if k not in _UNSUPPORTED}
        if out.get("type") == "object":
            out["additionalProperties"] = False
            out.setdefault("properties", {})
            out.setdefault("required", [])
        return out
    if isinstance(node, list):
        return [_clean_schema(v) for v in node]
    return node


@dataclass(frozen=True)
class Skill:
    intent: Intent
    description: str  # tells Claude what it does and when to call it
    args_model: type[SkillArgs]
    handler: Handler
    expose_to_llm: bool = True

    @property
    def tool_name(self) -> str:
        return self.intent.value.replace(".", "_")

    @property
    def tier(self) -> Tier:
        return tier_of(self.intent)

    def tool_param(self) -> dict[str, Any]:
        return {
            "name": self.tool_name,
            "description": self.description,
            "input_schema": _clean_schema(self.args_model.model_json_schema()),
            "strict": True,
            "eager_input_streaming": True,
        }

    async def run(self, raw_args: dict[str, Any], ctx: SkillContext) -> SkillResult:
        try:
            args = self.args_model.model_validate(raw_args)
        except ValidationError as e:
            return SkillResult(speech="Sorry, I didn't get that.", ok=False, detail=str(e))
        ctx.calls.append(SkillCall(self.intent, args.model_dump(exclude_none=True)))
        if ctx.dry_run:
            return SkillResult(speech="Done.", detail="dry run: no action taken")
        try:
            result = await self.handler(args, ctx)
        except Exception as e:
            log.exception("skill %s failed", self.intent)
            return SkillResult(speech="Sorry, that didn't work.", ok=False, detail=repr(e))
        if result.ok and self.intent not in NOT_LOGGED:
            ctx.notes.add_action(self.intent.value, result.speech, ctx.heard)
        return result


class SkillRegistry:
    def __init__(self, skills: Iterable[Skill]) -> None:
        self._by_intent = {s.intent: s for s in skills}
        self._by_tool = {s.tool_name: s for s in self._by_intent.values()}

    def __contains__(self, intent: Intent) -> bool:
        return intent in self._by_intent

    def get(self, intent: Intent) -> Skill:
        return self._by_intent[intent]

    def by_tool_name(self, name: str) -> Skill | None:
        return self._by_tool.get(name)

    def tool_params(self) -> list[dict[str, Any]]:
        """Claude tool definitions, in a fixed order so the prompt cache stays valid."""
        return [s.tool_param() for s in sorted(self._by_tool.values(), key=lambda s: s.tool_name)
                if s.expose_to_llm]  # fmt: skip
