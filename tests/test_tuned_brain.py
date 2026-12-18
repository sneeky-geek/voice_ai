"""The fine-tuned brain: its prompt format, actions, history, and the training data."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import AsyncIterator

from tommy.brain import Brain
from tommy.brain.compact import Turn, read_reply, render_prompt, write_calls
from tommy.brain.tuned import TunedBrain, to_skill
from tommy.skills import default_registry
from tommy.skills.base import SkillContext
from tommy.telemetry.trace import TurnTrace
from training.make_data import Exam, conversation


class FakeModel:
    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def __call__(self, prompt: str) -> AsyncIterator[str]:
        self.prompts.append(prompt)
        for ch in self.replies.pop(0):
            yield ch


def make(*replies: str, dry_run: bool = True) -> tuple[Brain, FakeModel, SkillContext]:
    ctx = SkillContext(dry_run=dry_run)
    registry = default_registry()
    model = FakeModel(*replies)
    return Brain(registry, ctx, TunedBrain(registry, ctx, model)), model, ctx


async def say(brain: Brain, text: str) -> str:
    return "".join([c async for c in brain.respond(text, TurnTrace())])


def test_calls_survive_writing_and_reading() -> None:
    calls = [("media_play", {"query": "jazz"}), ("media_next", {})]
    assert read_reply(write_calls(calls)) == (calls, "")
    assert read_reply("Hello there.") == ([], "Hello there.")
    assert read_reply("> media_play {broken") == ([], "")


def test_prompt_puts_action_results_before_the_next_line() -> None:
    p = render_prompt([Turn("a", "> media_next {}", "Next song.")], "b", "Monday")
    assert "Today is Monday." in p and "{arguments}" in p
    assert "(Tommy said: Next song.)\nb<|im_end|>" in p


async def test_actions_run_and_are_not_read_aloud() -> None:
    brain, _, ctx = make('> media_play {"query": "jazz"}\n> system_volume_set {"level": 20}')
    assert await say(brain, "some jazz, and keep it low") == "Done. Done."
    assert [c.intent.value for c in ctx.calls] == ["media.play", "system.volume_set"]


async def test_made_up_or_invalid_actions_do_nothing() -> None:
    brain, _, ctx = make("> launch_rocket {}", '> system_volume_set {"level": 900}')
    assert "didn't get that" in await say(brain, "launch the rocket now")
    assert "didn't get that" in await say(brain, "make it deafening")
    assert ctx.calls == []


async def test_small_slips_are_repaired() -> None:
    brain, model, ctx = make(
        '> media_play {"query": "Interstellar", "type": "movie"}',
        '> media_yotube_search {"query": "cricket"}',
        "Sure.",
    )
    await say(brain, "play that song from the movie interstellar")
    await say(brain, "i want to watch some cricket from yesterday")
    assert [(c.intent.value, c.args) for c in ctx.calls] == [
        ("media.play", {"query": "Interstellar"}),
        ("media.youtube_search", {"query": "cricket"}),
    ]
    await say(brain, "tell me more about it")
    assert 'movie"}' not in model.prompts[-1]


async def test_rule_actions_are_remembered_in_the_models_format() -> None:
    brain, model, _ = make("Sure.")
    await say(brain, "set a timer for 5 minutes")
    await say(brain, "sorry, make it 15")
    assert '> timer_set {"length": "5 minutes"}<|im_end|>' in model.prompts[0]


async def test_code_works_out_how_long_a_timer_is() -> None:
    brain, model, ctx = make(
        '> timer_set {"length": "forty minutes", "label": "nap"}',
        '> timer_set {"length": "an hour and a half"}',
        '> timer_set {"seconds": 90}',  # older models write seconds; still fine
        '> timer_set {"length": "a while"}',
        "Sure.",
    )
    for text in ("wake me up from my nap in forty minutes", "make that an hour and a half",
                 "ninety seconds then", "for a while"):  # fmt: skip
        await say(brain, text)
    assert [c.args for c in ctx.calls] == [
        {"seconds": 2400, "label": "nap"}, {"seconds": 5400}, {"seconds": 90},
    ]  # fmt: skip
    await say(brain, "thanks")
    assert '> timer_set {"length": "1 hour and 30 minutes"}<|im_end|>' in model.prompts[-1]


async def test_the_model_hears_how_dictation_ended_but_not_what_was_said() -> None:
    # For real: notes are kept in memory here, and nothing touches the Mac.
    brain, model, _ = make("> note_start {}", '> note_show {"what": "notes"}', dry_run=False)
    await say(brain, "I'd like to dictate a couple of things")
    assert await say(brain, "the budget is due friday") == ""
    assert await say(brain, "done") == "Saved 1 point."
    await say(brain, "read those back")
    assert "budget" not in model.prompts[-1]
    assert "done<|im_end|>\n<|im_start|>assistant\nSaved 1 point.<|im_end|>" in model.prompts[-1]


def test_training_examples_are_valid_and_not_from_the_evals() -> None:
    exam, registry, r = Exam(), default_registry(), random.Random(1)
    rows = [row for _ in range(150) for row in conversation(r, exam, Counter())]
    assert len(rows) > 300
    for row in rows:
        assert str(row["user"]) not in exam
        for name, args in read_reply(str(row["reply"]))[0]:
            skill = registry.by_tool_name(name)
            assert skill is not None and skill.expose_to_llm
            plain = to_skill(name, args)
            assert plain is not None, (row["user"], args)
            skill.args_model.model_validate(plain)
