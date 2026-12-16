"""Brain tests with a fake Claude client: no network, no cost."""

from __future__ import annotations

from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2

from tommy.brain import Brain
from tommy.brain.llm import ClaudeBrain
from tommy.intents import Intent
from tommy.skills import default_registry
from tommy.skills.base import SkillContext
from tommy.telemetry.trace import Stage, TurnPath, TurnTrace


def text_block(text: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=text)


def tool_block(name: str, args: Any, id_: str = "toolu_1") -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name=name, input=args, id=id_)


def reply(*content: SimpleNamespace, stop: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(content=list(content), stop_reason=stop)


class FakeStream:
    def __init__(self, message: SimpleNamespace) -> None:
        self._message = message

    async def __aenter__(self) -> FakeStream:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    def __aiter__(self) -> AsyncIterator[SimpleNamespace]:
        return self._events()

    async def _events(self) -> AsyncIterator[SimpleNamespace]:
        for block in self._message.content:
            if block.type == "text":
                yield SimpleNamespace(type="text", text=block.text)

    async def get_final_message(self) -> SimpleNamespace:
        return self._message


class FakeClient:
    """Returns scripted replies in order and records every request."""

    def __init__(self, *replies: SimpleNamespace | Exception) -> None:
        self._replies = list(replies)
        self.requests: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **request: Any) -> FakeStream:
        self.requests.append({**request, "messages": list(request["messages"])})
        nxt = self._replies.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return FakeStream(nxt)


def make(*replies: SimpleNamespace | Exception) -> tuple[Brain, FakeClient, SkillContext]:
    reg = default_registry()
    ctx = SkillContext(dry_run=True)
    client = FakeClient(*replies)
    llm = ClaudeBrain(reg, ctx, model="claude-opus-5-5", client=client)  # type: ignore[arg-type]
    return Brain(reg, ctx, llm), client, ctx


async def collect(brain: Brain, text: str, trace: TurnTrace | None = None) -> str:
    trace = trace or TurnTrace()
    return "".join([c async for c in brain.respond(text, trace)])


async def test_fast_path_skips_claude() -> None:
    brain, client, ctx = make()
    trace = TurnTrace()
    assert await collect(brain, "open safari", trace) == "Done."
    assert trace.path is TurnPath.FAST
    assert client.requests == []
    assert [c.intent for c in ctx.calls] == [Intent.OPEN_APP]


async def test_llm_tool_call_then_reply() -> None:
    brain, client, ctx = make(
        reply(
            tool_block("media_play", {"query": "relaxing jazz", "type": "playlist"}),
            stop="tool_use",
        ),
        reply(text_block("Playing some relaxing jazz.")),
    )
    trace = TurnTrace()
    out = await collect(brain, "play something relaxing", trace)
    assert out == "Playing some relaxing jazz."
    assert trace.path is TurnPath.LLM
    assert Stage.ACTION_STARTED in trace.marks_ns and Stage.LLM_FIRST_TOKEN in trace.marks_ns
    assert ctx.calls[0].intent is Intent.PLAY and ctx.calls[0].args["query"] == "relaxing jazz"
    # Second request carries the tool result back.
    last = client.requests[1]["messages"][-1]
    assert last["role"] == "user" and last["content"][0]["type"] == "tool_result"


def test_request_shape() -> None:
    _, client, _ = make(reply(text_block("hi")))
    llm = ClaudeBrain(default_registry(), SkillContext(), model="claude-opus-5-5", client=client)  # type: ignore[arg-type]
    req = llm._request()
    assert req["output_config"] == {"effort": "low"}
    assert req["fallbacks"] == "default" and req["betas"]
    assert req["cache_control"] == {"type": "ephemeral"}
    assert "speed" not in req
    assert any(t.get("type") == "web_search_20260318" for t in req["tools"])


async def test_bad_tool_args_return_error_result_not_action() -> None:
    brain, client, ctx = make(
        reply(tool_block("system_volume_set", {"level": "loud"}), stop="tool_use"),
        reply(text_block("What level?")),
    )
    await collect(brain, "make it loud-ish")
    assert ctx.calls == []
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True


async def test_unknown_tool_is_an_error_result() -> None:
    brain, client, _ = make(
        reply(tool_block("launch_rockets", {}), stop="tool_use"),
        reply(text_block("I can't do that.")),
    )
    assert await collect(brain, "launch the rockets") == "I can't do that."
    assert client.requests[1]["messages"][-1]["content"][0]["is_error"] is True


async def test_refusal_is_spoken() -> None:
    brain, _, ctx = make(reply(stop="refusal"))
    assert "can't help" in await collect(brain, "something bad")
    assert ctx.calls == []


async def test_follow_up_sees_fast_path_history() -> None:
    brain, client, _ = make(reply(text_block("Turning it up.")))
    await collect(brain, "open spotify")
    await collect(brain, "now make it a bit louder")
    contents = [m["content"] for m in client.requests[0]["messages"]]
    assert "open spotify" in contents[0] and contents[1] == "Done."


async def test_auth_error_is_spoken_and_history_reset() -> None:
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    err = anthropic.AuthenticationError(
        "no key", response=httpx2.Response(401, request=req), body=None
    )
    brain, client, _ = make(err, reply(text_block("ok")))
    assert "ant auth login" in await collect(brain, "what's the weather")
    await collect(brain, "hello there friend")
    assert len(client.requests[1]["messages"]) == 1


async def test_no_llm_configured() -> None:
    brain = Brain(default_registry(), SkillContext(dry_run=True), None)
    assert "simple commands" in await collect(brain, "what's the weather")


async def test_missing_credentials_are_spoken() -> None:
    err = TypeError('"Could not resolve authentication method. Expected one of api_key"')
    brain, _, _ = make(err)
    assert "ant auth login" in await collect(brain, "what's the weather")


def test_tool_names_are_unique_and_haiku_sends_no_fallback() -> None:
    from tommy.brain.llm import ClaudeBrain

    ctx = SkillContext(dry_run=True)
    client: Any = FakeClient()
    haiku = ClaudeBrain(default_registry(), ctx, model="claude-haiku-5-5", client=client)
    names = [t["name"] for t in haiku._tools]
    assert len(names) == len(set(names))
    assert "fallbacks" not in haiku._request()
    opus = ClaudeBrain(default_registry(), ctx, model="claude-opus-5-5", client=client)
    assert opus._request()["fallbacks"] == "default"
