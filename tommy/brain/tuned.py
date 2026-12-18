"""Tommy's own fine-tuned model (training/README.md): short prompt, actions as "> lines".

Served by Ollama in raw mode, so the text the model sees is exactly what it was trained
on. Any other engine works too: ``generate`` only has to stream text for a prompt.
"""

from __future__ import annotations

import difflib
import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence

import httpx
import ollama
from pydantic import ValidationError

from tommy import session
from tommy.brain.compact import Call, Turn, read_reply, render_prompt, write_calls
from tommy.skills.base import Skill, SkillCall, SkillContext, SkillRegistry
from tommy.spoken_numbers import parse_duration
from tommy.telemetry.trace import Stage, TurnTrace
from tommy.timers import describe_duration

log = logging.getLogger(__name__)

Generate = Callable[[str], AsyncIterator[str]]
MAX_HISTORY = 6  # turns; the same as in training


def ollama_generate(model: str, host: str, keep_alive: str = "30m") -> Generate:
    client = ollama.AsyncClient(host=host)

    async def generate(prompt: str) -> AsyncIterator[str]:
        stream = await client.generate(
            model=model,
            prompt=prompt,
            raw=True,
            stream=True,
            keep_alive=keep_alive,
            options={"temperature": 0, "num_ctx": 2048, "num_predict": 160, "stop": ["<|im_end|>"]},
        )
        async for part in stream:
            yield part.response or ""

    return generate


class TunedBrain:
    def __init__(
        self,
        registry: SkillRegistry,
        ctx: SkillContext,
        generate: Generate,
        *,
        conversation_timeout_s: float = 180.0,
    ) -> None:
        self._registry = registry
        self._ctx = ctx
        self._generate = generate
        self._timeout = conversation_timeout_s
        self._history: list[Turn] = []
        self._last_turn = 0.0

    async def warm_up(self) -> None:
        async for _ in self._generate(render_prompt([], "Hello.", _today())):
            pass

    def _recent(self) -> list[Turn]:
        if time.monotonic() - self._last_turn > self._timeout:
            self._history = []
        self._last_turn = time.monotonic()
        # A turn the user interrupted before any words came out has nothing to remember.
        self._history = [t for t in self._history if t.reply][-MAX_HISTORY:]
        return self._history

    def remember_fast_path(
        self, user_text: str, reply: str, calls: Sequence[SkillCall] = ()
    ) -> None:
        """Record what a rule did in the model's own format, so "no, I meant…" works."""
        history = self._recent()
        done: list[Call] = []
        for c in calls:
            skill = self._registry.get(c.intent)
            if skill.expose_to_llm:
                done.append((skill.tool_name, to_model(skill.tool_name, c.args)))
        turn = Turn(user_text, reply)
        if done:
            turn = Turn(user_text, write_calls(done), reply, done)
        history.append(turn)

    async def respond(self, user_text: str, trace: TurnTrace) -> AsyncIterator[str]:
        history = self._recent()
        prompt = render_prompt(history, user_text, _today(), session.now_line(self._ctx))
        turn = Turn(user_text)
        history.append(turn)
        acting: bool | None = None  # unknown until the first character arrives
        try:
            async for piece in self._generate(prompt):
                if not turn.reply:
                    piece = piece.lstrip()
                if not piece:
                    continue
                if acting is None:
                    trace.mark(Stage.LLM_FIRST_TOKEN)
                    acting = piece.startswith(">")
                turn.reply += piece
                if not acting:
                    yield piece
        except httpx.ConnectError:
            yield "I can't reach Ollama. Start the Ollama app and try again."
            return
        except ollama.ResponseError as e:
            log.error("Ollama error: %s", e)
            yield "Sorry, something went wrong on my end."
            return
        if acting:
            turn.reply = turn.reply.strip()
            turn.calls = self._repair(read_reply(turn.reply)[0])
            if turn.calls:  # remember what was done, not the slip
                turn.reply = write_calls(turn.calls)
            turn.result = await self._act(turn.calls, trace)
            yield turn.result
        elif acting is None:
            yield "Sorry, what was that?"

    def _repair(self, calls: list[Call]) -> list[Call]:
        """Fix small slips ("media_youtube_serch", an option that doesn't exist); drop the rest."""
        names = {str(t["name"]) for t in self._registry.tool_params()}
        out: list[Call] = []
        for name, args in calls:
            close = [name] if name in names else difflib.get_close_matches(name, names, 1, 0.75)
            skill = self._registry.by_tool_name(close[0]) if close else None
            plain = to_skill(skill.tool_name, args) if skill else None
            good = _valid_args(skill, plain) if skill and plain is not None else None
            if skill is None or good is None:
                log.warning("the model wrote an invalid action: %s %s", name, args)
                continue
            if (skill.tool_name, good) != (name, plain):
                log.info("repaired %s %s", name, args)
            out.append((skill.tool_name, to_model(skill.tool_name, good)))
        return out

    async def _act(self, calls: list[Call], trace: TurnTrace) -> str:
        spoken: list[str] = []
        for name, args in calls:
            skill = self._registry.by_tool_name(name)
            if skill is None or not skill.expose_to_llm:
                log.warning("the model made up an action: %s", name)
                continue
            if Stage.ACTION_STARTED not in trace.marks_ns:
                trace.mark(Stage.ACTION_STARTED)
            log.info("action %s %s", name, args)
            plain = to_skill(name, args) or {}  # repaired already, so never None here
            spoken.append((await skill.run(plain, self._ctx)).speech)  # validates args first
        return " ".join(spoken) or "Sorry, I didn't get that."


def to_skill(name: str, args: dict[str, object]) -> dict[str, object] | None:
    """The model's arguments as the skill takes them; None if they make no sense.

    The model copies a timer's length as the user said it ("forty minutes", "an hour and a
    half"), and code works out the seconds: a small model is good at spotting the length and
    bad at arithmetic. A model that writes seconds itself still works.
    """
    if name == "timer_set" and "length" in args:
        seconds = parse_duration(str(args["length"]))
        rest = {k: v for k, v in args.items() if k != "length"}
        return None if seconds is None else {"seconds": seconds, **rest}
    return args


def to_model(name: str, args: dict[str, object]) -> dict[str, object]:
    """The skill's arguments as the model writes them (the reverse of ``to_skill``)."""
    seconds = args.get("seconds")
    if name == "timer_set" and isinstance(seconds, int):
        rest = {k: v for k, v in args.items() if k != "seconds"}
        return {"length": describe_duration(seconds), **rest}
    return args


def _valid_args(skill: Skill, args: dict[str, object]) -> dict[str, object] | None:
    """The arguments without any invalid optional ones; None if a required one is wrong."""
    try:
        skill.args_model.model_validate(args)
        return args
    except ValidationError as e:
        bad = {str(err["loc"][0]) for err in e.errors() if err["loc"]}
    if any(f.is_required() for k, f in skill.args_model.model_fields.items() if k in bad):
        return None
    return {k: v for k, v in args.items() if k not in bad}


def _today() -> str:
    now = time.localtime()
    return f"{time.strftime('%A', now)}, {now.tm_mday} {time.strftime('%B %Y', now)}"
