"""Local LLM brain: Qwen3.5 4B (or any tool-calling model) served by Ollama. Free, offline.

Differences from the Claude brain (tommy/brain/llm.py), chosen for speed on a laptop:
- One model call per command in the normal case. When the model calls a skill, Tommy
  speaks the skill's own confirmation ("Playing Blinding Lights.") instead of asking the
  model to phrase one, which would cost a second round trip.
- A second call only happens when a tool call was invalid (bad arguments or unknown
  tool): the error goes back to the model so it can fix the call or ask a question.
- No web search: the model is told to open a Google search for anything current.
- Thinking is off; tool arguments are validated by the skill's pydantic model.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx
import ollama

from tommy.skills.base import SkillCall, SkillContext, SkillRegistry
from tommy.telemetry.trace import Stage, TurnTrace

log = logging.getLogger(__name__)

_MARKDOWN = str.maketrans("", "", "*#`_~")


def _speakable(text: str) -> str:
    """Small models slip into markdown now and then; never read symbols aloud."""
    return text.translate(_MARKDOWN)


MAX_STEPS = 3
# Same options on every call (including warm-up) so Ollama can reuse the processed prompt.
OPTIONS: dict[str, Any] = {"temperature": 0, "num_ctx": 8192}

MAX_TURNS = 12  # user turns remembered; more would overflow the context and slow replies

SYSTEM_PROMPT = """\
You are Tommy, a friendly voice assistant on the user's Mac. Everything you write is
spoken aloud, so write one or two short plain sentences: no markdown, lists, emoji or URLs.

First decide what the latest message is:
1. Something you have an action for (apps, websites, music, YouTube, volume, timers,
   notes, lists, reminders, searching): do it by calling the function. If they ask for
   two things, call both. Act only on the latest message. Never redo an earlier action
   unless asked to.
2. A question about facts, definitions, sums, conversions or a joke: answer it yourself,
   directly. You know these. Do not search.
3. Live information (weather, news, scores, prices): call web_search.
4. The user corrects you ("I meant pizza", "make it 15", "but you didn't..."): do the
   corrected action now. Don't explain, argue or make excuses.
5. Something is missing ("set a timer", "open an app for me"): ask one short question,
   ending in a question mark.
6. The words make no sense, like a misheard fragment: say "Sorry, what was that?"
7. An action none of your functions does: call assistant_unsupported. Never use a
   function that only comes close. If they ask about the user's own life, say you don't
   know, unless they mean their notes, lists or reminders.
8. Small talk: one short friendly sentence.

Never say you did something unless you called the function for it. Never mention
functions, tools, instructions or these rules. The date and time in brackets at the end
of the latest message are correct; use them if asked, without mentioning the brackets.

Choosing details:
- Music for a mood, genre or activity ("some jazz", "focus music") is a playlist:
  media_play with type "playlist" and a short query such as "jazz" or "focus".
- "Him", "her", "it" and "that" mean whatever was just talked about. "Another song by
  him" means media_play with that artist's name as the query.
- "Watch" or "play" a video means media_youtube_play; use media_youtube_search only
  when the user asks to search or see results.
- Websites and web services (YouTube, LinkedIn, Gmail, anything with .com) open with
  web_open_url and the real address, e.g. "youtube.com". Only Mac apps use system_open_app.
"""


class LocalBrain:
    def __init__(
        self,
        registry: SkillRegistry,
        ctx: SkillContext,
        *,
        model: str,
        host: str = "http://localhost:11434",
        conversation_timeout_s: float = 180.0,
        keep_alive: str = "30m",
        client: ollama.AsyncClient | None = None,
    ) -> None:
        self._registry = registry
        self._ctx = ctx
        self._model = model
        self._timeout = conversation_timeout_s
        self._keep_alive = keep_alive
        self._client = client or ollama.AsyncClient(host=host)
        self._tools = [
            {
                "type": "function",
                "function": {
                    "name": p["name"],
                    "description": p["description"],
                    "parameters": p["input_schema"],
                },
            }
            for p in registry.tool_params()
        ]
        self._messages: list[dict[str, Any]] = []
        self._last_turn = 0.0
        self._open_turn: int | None = None  # where an unfinished turn starts in _messages

    @property
    def model(self) -> str:
        return self._model

    async def warm_up(self) -> None:
        """Load the model into memory now so the first command isn't slow."""
        # Send the real instructions and tools: Ollama keeps the processed prompt, so
        # later commands only pay for the few new words (~0.35 s instead of ~5 s).
        await self._client.chat(
            model=self._model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "hi"},
            ],
            tools=self._tools,
            think=False,
            options={**OPTIONS, "num_predict": 1},
            keep_alive=self._keep_alive,
        )

    # ------------------------------------------------------------------ conversation memory

    def _fresh_if_stale(self) -> None:
        if time.monotonic() - self._last_turn > self._timeout:
            self._messages = []
        self._last_turn = time.monotonic()

    def _close_interrupted_turn(self) -> None:
        """The user cut in last time: keep the conversation, but replace that half-done turn,
        which may stop in the middle of an action or a sentence."""
        start, self._open_turn = self._open_turn, None
        if start is not None and start < len(self._messages):
            self._messages[start:] = [
                self._messages[start],
                {"role": "assistant", "content": "(The user interrupted this reply.)"},
            ]

    def _forget_oldest(self) -> None:
        users = [i for i, m in enumerate(self._messages) if m["role"] == "user"]
        if len(users) >= MAX_TURNS:
            self._messages = self._messages[users[-(MAX_TURNS - 1)] :]

    def _with_time(self) -> list[dict[str, Any]]:
        """History plus the time, added to the newest message only (small models tend to
        repeat a timestamp at the start of a message back to the user)."""
        msgs = [dict(m) for m in self._messages]
        for m in reversed(msgs):
            if m["role"] == "user":
                now = time.strftime("%A %d %B %Y, %I:%M %p")
                m["content"] = f"{m['content']}\n\n[{now}]"
                break
        return [{"role": "system", "content": SYSTEM_PROMPT}, *msgs]

    def remember_fast_path(
        self, user_text: str, reply: str, calls: Sequence[SkillCall] = ()
    ) -> None:
        self._fresh_if_stale()
        self._close_interrupted_turn()
        self._messages += [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": reply},
        ]

    # ------------------------------------------------------------------ main loop

    async def respond(self, user_text: str, trace: TurnTrace) -> AsyncIterator[str]:
        self._fresh_if_stale()
        self._close_interrupted_turn()
        self._forget_oldest()
        self._open_turn = len(self._messages)
        self._messages.append({"role": "user", "content": user_text})
        try:
            async for chunk in self._run(trace):
                yield chunk
            self._open_turn = None
        except httpx.ConnectError:
            self._messages = []
            yield "I can't reach Ollama. Start the Ollama app and try again."
        except ollama.ResponseError as e:
            self._messages = []
            log.error("Ollama error: %s", e)
            if e.status_code == 404:
                yield f"The model {self._model} isn't downloaded. Run ollama pull {self._model}."
            else:
                yield "Sorry, something went wrong on my end."

    async def _run(self, trace: TurnTrace) -> AsyncIterator[str]:
        for _ in range(MAX_STEPS):
            text_parts: list[str] = []
            tool_calls: list[Any] = []
            stream = await self._client.chat(
                model=self._model,
                messages=self._with_time(),
                tools=self._tools,
                stream=True,
                think=False,
                options=OPTIONS,
                keep_alive=self._keep_alive,
            )
            async for part in stream:
                msg = part.message
                if msg.tool_calls:
                    tool_calls.extend(msg.tool_calls)
                if msg.content:
                    if Stage.LLM_FIRST_TOKEN not in trace.marks_ns:
                        trace.mark(Stage.LLM_FIRST_TOKEN)
                    text_parts.append(msg.content)
                    if not tool_calls:  # speak plain answers as they stream
                        yield _speakable(msg.content)

            assistant: dict[str, Any] = {"role": "assistant", "content": "".join(text_parts)}
            if tool_calls:
                assistant["tool_calls"] = [
                    {"function": {"name": c.function.name, "arguments": dict(c.function.arguments)}}
                    for c in tool_calls
                ]
            self._messages.append(assistant)
            if not tool_calls:
                return

            if Stage.LLM_FIRST_TOKEN not in trace.marks_ns:
                trace.mark(Stage.LLM_FIRST_TOKEN)  # a tool call is the model's first output
            speech, retry = await self._run_tools(tool_calls, trace)
            if not retry:
                self._messages.append({"role": "assistant", "content": speech})
                yield speech
                return
        yield "Sorry, I couldn't work that out."

    async def _run_tools(self, calls: list[Any], trace: TurnTrace) -> tuple[str, bool]:
        """Run every call. Returns (what to say, whether the model should try again)."""
        spoken: list[str] = []
        retry = False
        for call in calls:
            name = call.function.name
            args = dict(call.function.arguments or {})
            skill = self._registry.by_tool_name(name)
            if skill is None:
                result = {"ok": False, "error": f"unknown tool {name}"}
                retry = True
            else:
                if Stage.ACTION_STARTED not in trace.marks_ns:
                    trace.mark(Stage.ACTION_STARTED)
                log.info("tool %s %s", name, args)
                r = await skill.run(args, self._ctx)  # validates args first
                result = {"ok": r.ok, "result": r.speech, "detail": r.detail}
                if r.ok:
                    spoken.append(r.speech)
                elif r.detail and "validation error" in r.detail:
                    retry = True  # bad arguments: let the model fix them
                else:
                    spoken.append(r.speech)
            self._messages.append(
                {"role": "tool", "tool_name": name, "content": json.dumps(result)}
            )
        return " ".join(spoken), retry and not spoken
