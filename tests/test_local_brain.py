"""Local (Ollama) brain tests with a fake client: no model needed."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import httpx
import ollama

from tommy.brain import Brain
from tommy.brain.local import LocalBrain
from tommy.intents import Intent
from tommy.skills import default_registry
from tommy.skills.base import SkillContext
from tommy.telemetry.trace import Stage, TurnTrace


def chunk(content: str = "", calls: list[tuple[str, dict[str, Any]]] | None = None) -> Any:
    tool_calls = [
        SimpleNamespace(function=SimpleNamespace(name=n, arguments=a)) for n, a in calls or []
    ]
    return SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls or None))


class FakeOllama:
    def __init__(self, *turns: list[Any] | Exception) -> None:
        self._turns = list(turns)
        self.requests: list[dict[str, Any]] = []

    async def chat(self, **request: Any) -> AsyncIterator[Any]:
        self.requests.append({**request, "messages": list(request["messages"])})
        nxt = self._turns.pop(0)
        if isinstance(nxt, Exception):
            raise nxt

        async def gen() -> AsyncIterator[Any]:
            for c in nxt:
                yield c

        return gen()


def make(*turns: list[Any] | Exception) -> tuple[Brain, FakeOllama, SkillContext]:
    reg = default_registry()
    ctx = SkillContext(dry_run=True)
    client = FakeOllama(*turns)
    llm = LocalBrain(reg, ctx, model="qwen3.5:4b", client=client)  # type: ignore[arg-type]
    return Brain(reg, ctx, llm), client, ctx


async def collect(brain: Brain, text: str, trace: TurnTrace | None = None) -> str:
    return "".join([c async for c in brain.respond(text, trace or TurnTrace())])


async def test_tool_call_speaks_skill_result_in_one_round_trip() -> None:
    brain, client, ctx = make([chunk(calls=[("media_play", {"query": "chill lofi"})])])
    trace = TurnTrace()
    assert await collect(brain, "play something chill", trace) == "Done."
    assert len(client.requests) == 1
    assert ctx.calls[0].intent is Intent.PLAY
    assert Stage.ACTION_STARTED in trace.marks_ns


async def test_plain_answer_streams() -> None:
    brain, _, ctx = make([chunk("Canberra "), chunk("is the capital.")])
    assert await collect(brain, "what's the capital of australia") == "Canberra is the capital."
    assert ctx.calls == []


async def test_bad_args_go_back_to_model_once() -> None:
    brain, client, ctx = make(
        [chunk(calls=[("system_volume_set", {"level": "loud"})])],
        [chunk("What volume level?")],
    )
    assert await collect(brain, "make it loud-ish") == "What volume level?"
    assert ctx.calls == []
    assert client.requests[1]["messages"][-1]["role"] == "tool"


async def test_tools_use_ollama_format() -> None:
    brain, client, _ = make([chunk("hi")])
    await collect(brain, "hello there tommy friend")
    tool = client.requests[0]["tools"][0]
    assert tool["type"] == "function" and {"name", "parameters"} <= tool["function"].keys()
    assert client.requests[0]["think"] is False
    assert client.requests[0]["messages"][0]["role"] == "system"


async def test_ollama_not_running() -> None:
    brain, _, _ = make(httpx.ConnectError("refused"))
    assert "Ollama" in await collect(brain, "what's the weather")


async def test_model_not_downloaded() -> None:
    brain, _, _ = make(ollama.ResponseError("model not found", 404))
    assert "ollama pull qwen3.5:4b" in await collect(brain, "what's the weather")


async def test_okay_does_not_reach_the_model_but_answers_to_questions_do() -> None:
    brain, client, ctx = make([chunk("Which app should I open?")], [chunk("Sure.")])
    assert await collect(brain, "okay") == ""
    assert client.requests == []
    await collect(brain, "can you open an app for me somehow")
    assert await collect(brain, "yes please") == "Sure."  # it was asked, so "yes" matters
    assert len(client.requests) == 2 and ctx.calls == []


async def test_two_fast_commands_both_run() -> None:
    brain, client, ctx = make()
    await collect(brain, "open spotify and set the volume to 40")
    assert [c.intent.value for c in ctx.calls] == ["system.open_app", "system.volume_set"]
    assert client.requests == []


async def test_interrupting_keeps_the_conversation() -> None:
    brain, client, _ = make([chunk("First answer.")], [chunk("A long"), chunk(" story")],
                            [chunk("Third.")])  # fmt: skip
    await collect(brain, "tell me about the ocean")
    talking = brain.respond("tell me about the stars", TurnTrace())
    await anext(talking)
    await talking.aclose()  # type: ignore[attr-defined]
    await collect(brain, "tell me about the first topic")
    seen = [m["content"] for m in client.requests[-1]["messages"]]
    assert "First answer." in seen
    assert any("interrupted" in c for c in seen)


async def test_old_turns_are_forgotten() -> None:
    brain, client, _ = make(*[[chunk("ok then")] for _ in range(20)])
    for i in range(20):
        await collect(brain, f"tell me fact number {i}")
    users = [m for m in client.requests[-1]["messages"] if m["role"] == "user"]
    # The older half goes at once (at 12 turns), so most requests start the same way.
    assert len(users) == 8 and "number 12" in users[0]["content"]
    before, after = client.requests[-2]["messages"], client.requests[-1]["messages"]
    assert after[: len(before)] == before  # earlier messages unchanged: Ollama reuses them
