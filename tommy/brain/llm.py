"""Claude as Tommy's brain for everything the fast path can't handle.

Each user turn streams one or more Messages API calls:
  1. Claude streams text (spoken immediately, sentence by sentence) and/or tool calls.
  2. Tommy runs the tool calls (skills), sends results back, and Claude continues.
  3. Repeat until Claude stops calling tools.

Latency choices: low effort (thinking kept short), streaming everything, prompt
caching of the stable system prompt + tools, optional fast mode.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import anthropic

from tommy import session
from tommy.skills.base import SkillCall, SkillContext, SkillRegistry
from tommy.telemetry.trace import Stage, TurnTrace

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
NOT_SIGNED_IN = "I'm not connected to Claude yet. Run ant auth login to sign in."
GOOGLE_TOOL = "open_google_search"  # our "show me the results in Chrome" skill
MAX_STEPS = 6  # tool-call rounds per user turn

SYSTEM_PROMPT = """\
You are Tommy, a voice assistant running on the user's Mac. Everything you write is \
converted to speech, so:
- Reply in one or two short spoken sentences. No markdown, lists, emoji, URLs or code.
- Write numbers, times and units the way a person would say them.
- Don't narrate what you're about to do at length; a short phrase like "Sure." is enough.

How to act:
- When the user asks you to do something on the Mac (apps, volume, timers, music, YouTube, \
websites, searches), call the matching tool. Don't claim you did something unless a tool \
result says it worked; if a tool fails, say so briefly.
- For questions about facts, news, weather, sports or anything current, use web search and \
answer in a sentence or two. For general knowledge you are sure of, just answer.
- If a request is ambiguous or missing something essential (e.g. "open it", "set a timer" \
with no duration), ask one short question instead of guessing.
- You cannot book, buy or pay for anything yet. If asked, say that booking is coming soon.
- Each user message starts, in brackets, with the local date and time and what is going on \
("Now:" the song playing, running timers, lists). A conversation's first message may also say \
what you did "Earlier:". Use these for "pause it", "what's playing", "cancel the timer" and \
time questions, without mentioning the brackets. For things done longer ago, call \
assistant_history.
"""


class ClaudeBrain:
    def __init__(
        self,
        registry: SkillRegistry,
        ctx: SkillContext,
        *,
        model: str,
        effort: str = "low",
        fast_mode: bool = False,
        conversation_timeout_s: float = 180.0,
        client: anthropic.AsyncAnthropic | None = None,
    ) -> None:
        self._registry = registry
        self._ctx = ctx
        self._model = model
        self._effort = effort
        self._fast = fast_mode
        self._timeout = conversation_timeout_s
        self._client = client or anthropic.AsyncAnthropic(max_retries=1)
        self._tools: list[Any] = [
            # Claude's own web search is also called "web_search", and names must be unique.
            *(
                {**t, "name": GOOGLE_TOOL} if t["name"] == "web_search" else t
                for t in registry.tool_params()
            ),
            {"type": "web_search_20260318", "name": "web_search", "max_uses": 3},
        ]
        self._messages: list[Any] = []
        self._last_turn = 0.0

    # ------------------------------------------------------------------ conversation memory

    def _start_turn(self, user_text: str) -> None:
        # A fresh conversation after a quiet period; history is only ever appended to,
        # never edited, so prompt caching and preserved thinking stay valid.
        if time.monotonic() - self._last_turn > self._timeout:
            self._messages = []
        self._last_turn = time.monotonic()
        self._messages.append({"role": "user", "content": self._stamped(user_text)})

    def _stamped(self, user_text: str) -> str:
        """'[time · Now: …] words', and on a conversation's first message what was done
        before it ("Earlier: …"). Facts kept by code (tommy/session.py)."""
        stamp = " · ".join(filter(None, [time.strftime("%a %d %b %Y, %H:%M %Z"),
                                         session.now_line(self._ctx)]))  # fmt: skip
        earlier = session.earlier(self._ctx, before=time.time()) if not self._messages else ""
        return f"[{stamp}]{f' [{earlier}]' if earlier else ''} {user_text}"

    def remember_fast_path(
        self, user_text: str, reply: str, calls: Sequence[SkillCall] = ()
    ) -> None:
        """Record a fast-path exchange so follow-ups like 'turn it up' have context."""
        if time.monotonic() - self._last_turn > self._timeout:
            self._messages = []
        self._last_turn = time.monotonic()
        self._messages += [
            {"role": "user", "content": self._stamped(user_text)},
            {"role": "assistant", "content": reply},
        ]

    # ------------------------------------------------------------------ main loop

    async def respond(self, user_text: str, trace: TurnTrace) -> AsyncIterator[str]:
        self._start_turn(user_text)
        try:
            async for chunk in self._run(trace):
                yield chunk
        except asyncio.CancelledError:
            # Interrupted mid-turn: the history may end in an unanswered tool call.
            # Start clean rather than editing history.
            self._messages = []
            raise
        except anthropic.AuthenticationError:
            self._messages = []
            yield NOT_SIGNED_IN
        except TypeError as e:
            # The SDK raises TypeError when it finds no credentials at all.
            if "authentication" not in str(e):
                raise
            self._messages = []
            yield NOT_SIGNED_IN
        except anthropic.APIConnectionError:
            self._messages = []
            yield "I can't reach the internet right now."
        except anthropic.APIStatusError as e:
            self._messages = []
            log.error("Claude API error: %s", e)
            yield "Sorry, something went wrong on my end."

    async def _run(self, trace: TurnTrace) -> AsyncIterator[str]:
        for _ in range(MAX_STEPS):
            message = None
            for attempt in range(2):
                try:
                    async with self._client.beta.messages.stream(**self._request()) as stream:
                        async for event in stream:
                            if event.type == "text" and event.text:
                                if Stage.LLM_FIRST_TOKEN not in trace.marks_ns:
                                    trace.mark(Stage.LLM_FIRST_TOKEN)
                                yield event.text
                        message = await stream.get_final_message()
                    break
                except ValueError:
                    # Tool input JSON the SDK couldn't parse at all; re-issue once.
                    if attempt == 1:
                        raise
            assert message is not None
            self._messages.append({"role": "assistant", "content": message.content})

            if message.stop_reason == "refusal":
                yield "Sorry, I can't help with that."
                return
            if message.stop_reason == "pause_turn":
                continue  # server-side web search paused; resend to resume
            tool_uses = [b for b in message.content if b.type == "tool_use"]
            if not tool_uses:
                return
            if message.stop_reason == "max_tokens":
                yield "Sorry, I lost my train of thought."
                self._messages = []
                return
            results = await asyncio.gather(*(self._run_tool(b, trace) for b in tool_uses))
            self._messages.append({"role": "user", "content": list(results)})
        yield "Sorry, that took too many steps."

    def _request(self) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": self._model,
            "max_tokens": 4096,
            "system": SYSTEM_PROMPT,
            "tools": self._tools,
            "messages": self._messages,
            "output_config": {"effort": self._effort},
            # Cache the stable prefix (tools + system + earlier turns).
            "cache_control": {"type": "ephemeral"},
        }
        if "haiku" not in self._model:  # Haiku has no fallback model
            # If Claude declines for policy reasons, retry on the recommended fallback model.
            request["betas"] = [FALLBACK_BETA]
            request["fallbacks"] = "default"
        if self._fast:
            request["speed"] = "fast"
        return request

    async def _run_tool(self, block: Any, trace: TurnTrace) -> dict[str, Any]:
        skill = self._registry.by_tool_name(
            "web_search" if block.name == GOOGLE_TOOL else block.name
        )
        if skill is None:
            return _tool_error(block.id, f"unknown tool {block.name}")
        if not isinstance(block.input, dict):
            return _tool_error(block.id, json.dumps({"INVALID_JSON": json.dumps(block.input)}))
        if Stage.ACTION_STARTED not in trace.marks_ns:
            trace.mark(Stage.ACTION_STARTED)
        log.info("tool %s %s", block.name, block.input)
        result = await skill.run(block.input, self._ctx)  # validates args first
        content = json.dumps({"ok": result.ok, "result": result.speech, "detail": result.detail})
        return {
            "type": "tool_result",
            "tool_use_id": block.id,
            "content": content,
            "is_error": not result.ok,
        }


def _tool_error(tool_use_id: str, message: str) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": message, "is_error": True}
