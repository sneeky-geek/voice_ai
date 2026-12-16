"""Tommy's own fine-tuned model (training/README.md): short prompt, actions as "> lines".

Served by Ollama in raw mode, so the text the model sees is exactly what it was trained
on. Any other engine works too: ``generate`` only has to stream text for a prompt.
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence

import httpx
import ollama

from tommy.brain.compact import Call, Turn, read_reply, render_prompt, write_calls
from tommy.skills.base import SkillCall, SkillContext, SkillRegistry
from tommy.telemetry.trace import Stage, TurnTrace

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
                done.append((skill.tool_name, c.args))
        turn = Turn(user_text, reply)
        if done:
            turn = Turn(user_text, write_calls(done), reply, done)
        history.append(turn)

    async def respond(self, user_text: str, trace: TurnTrace) -> AsyncIterator[str]:
        history = self._recent()
        prompt = render_prompt(history, user_text, _today())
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
            turn.calls, _ = read_reply(turn.reply)
            turn.result = await self._act(turn.calls, trace)
            yield turn.result
        elif acting is None:
            yield "Sorry, what was that?"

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
            spoken.append((await skill.run(args, self._ctx)).speech)  # validates args first
        return " ".join(spoken) or "Sorry, I didn't get that."


def _today() -> str:
    now = time.localtime()
    return f"{time.strftime('%A', now)}, {now.tm_mday} {time.strftime('%B %Y', now)}"
