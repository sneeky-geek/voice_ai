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

from tommy import session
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
   function that only comes close.
8. A clear question about the user's own things ("where did I park?", "what's the
   garage code?"): call note_show with a word or two to look for. Only after that may
   you say you don't know. A few words that aren't a question go to rule 6.
9. Small talk: one short friendly sentence.

Never say you did something unless you called the function for it. Never mention
functions, tools, instructions or these rules. Each message ends, in brackets, with
when it was said and what was going on ("Now:" the song playing, timers, lists); the
latest one is now. The first message may also say what you did "Earlier:". Use these
for "pause it", "what's playing", "cancel the timer" and the like, without mentioning
the brackets. For things done longer ago, call assistant_history.

Choosing details:
- Music for a mood, genre or activity ("some jazz", "focus music") is a playlist:
  media_play with type "playlist" and a short query such as "jazz" or "focus".
- "Him", "her", "it" and "that" mean whatever was just talked about. "Another song by
  him" means media_play with that artist's name as the query.
- "Watch" or "play" a video means media_youtube_play; use media_youtube_search only
  when the user asks to search or see results.
- Websites and web services (YouTube, LinkedIn, Gmail, anything with .com) open with
  web_open_url and the real address, e.g. "youtube.com". Only Mac apps use system_open_app.
- Reminders: put a time in "when" only if the user said one. If not, leave it out and
  Tommy will ask.
- A wrong list item ("not odds, oats"): note_remove the wrong one, then list_add the
  right one.
- Timers: to change one's length ("make it 15"), call timer_set again with the new
  length: it replaces the old one. To stop one, timer_cancel.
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
        self._times: list[float] = []  # when each user message in _messages was said
        self._tell_earlier = True  # the next first message gets the "Earlier:" line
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
            # Keep the facts, drop the chat: "Earlier:" says what was done.
            self._messages, self._times, self._tell_earlier = [], [], True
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
        """Drop the older half at once, not one turn per turn: Ollama reuses the work it did
        on an unchanged start of the conversation, and dropping one turn changes it."""
        users = [i for i, m in enumerate(self._messages) if m["role"] == "user"]
        if len(users) >= MAX_TURNS:
            self._messages = self._messages[users[-(MAX_TURNS // 2)] :]
            self._times = self._times[-(MAX_TURNS // 2) :]
            self._tell_earlier = True  # what the dropped turns did

    def _add_earlier(self) -> None:
        """Say what was done before the first message the model sees. Only when the start
        of the conversation changes anyway, so Ollama's reuse of earlier work isn't lost."""
        if not self._tell_earlier or not self._messages:
            return
        self._tell_earlier = False
        line = session.earlier(self._ctx, before=self._times[0] if self._times else time.time())
        first = next(m for m in self._messages if m["role"] == "user")
        if line:
            first["content"] = f"{first['content']}\n[{line}]"

    def _with_system(self) -> list[dict[str, Any]]:
        return [{"role": "system", "content": SYSTEM_PROMPT}, *self._messages]

    def remember_fast_path(
        self, user_text: str, reply: str, calls: Sequence[SkillCall] = ()
    ) -> None:
        self._fresh_if_stale()
        self._close_interrupted_turn()
        self._messages += [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": reply},
        ]
        self._times.append(time.time())

    # ------------------------------------------------------------------ main loop

    async def respond(self, user_text: str, trace: TurnTrace) -> AsyncIterator[str]:
        self._fresh_if_stale()
        self._close_interrupted_turn()
        self._forget_oldest()
        self._open_turn = len(self._messages)
        # The time goes at the end (small models repeat a timestamp that starts a message)
        # and stays: changing an old message would make Ollama reread the whole conversation.
        stamp = " · ".join(filter(None, [time.strftime("%A %d %B %Y, %I:%M %p"),
                                         session.now_line(self._ctx)]))  # fmt: skip
        self._messages.append({"role": "user", "content": f"{user_text}\n\n[{stamp}]"})
        self._times.append(time.time())
        self._add_earlier()
        try:
            async for chunk in self._run(trace):
                yield chunk
            self._open_turn = None
        except httpx.ConnectError:
            self._messages, self._times = [], []
            yield "I can't reach Ollama. Start the Ollama app and try again."
        except ollama.ResponseError as e:
            self._messages, self._times = [], []
            log.error("Ollama error: %s", e)
            if e.status_code == 404:
                yield f"The model {self._model} isn't downloaded. Run ollama pull {self._model}."
            else:
                yield "Sorry, something went wrong on my end."

    async def _run(self, trace: TurnTrace) -> AsyncIterator[str]:
        for _ in range(MAX_STEPS):
            tool_calls: list[Any] = []
            stream = await self._client.chat(
                model=self._model,
                messages=self._with_system(),
                tools=self._tools,
                stream=True,
                think=False,
                options=OPTIONS,
                keep_alive=self._keep_alive,
            )
            guard = session.EchoGuard()  # never read out a copied "Now:" line
            async for part in stream:
                msg = part.message
                if msg.tool_calls:
                    tool_calls.extend(msg.tool_calls)
                if msg.content:
                    if Stage.LLM_FIRST_TOKEN not in trace.marks_ns:
                        trace.mark(Stage.LLM_FIRST_TOKEN)
                    safe = guard.feed(msg.content)
                    if safe and not tool_calls:  # speak plain answers as they stream
                        yield _speakable(safe)
            if (rest := guard.finish()) and not tool_calls:
                yield _speakable(rest)
            if guard.stopped and not guard.kept.strip() and not tool_calls:
                yield "Sorry, what was that?"  # the whole reply was a copied "Now:" line
                guard.kept = "Sorry, what was that?"

            # Remember the reply without a copied "Now:" line, or the model copies it again.
            assistant: dict[str, Any] = {"role": "assistant", "content": guard.kept.rstrip()}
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
