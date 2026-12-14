from __future__ import annotations

from typing import Any

from tommy.intents import Intent, Tier
from tommy.skills import default_registry
from tommy.skills.base import SkillContext, SkillResult, _clean_schema


def _walk(node: Any) -> list[dict[str, Any]]:
    if isinstance(node, dict):
        return [node, *[x for v in node.values() for x in _walk(v)]]
    if isinstance(node, list):
        return [x for v in node for x in _walk(v)]
    return []


def test_tool_params_are_strict_and_valid() -> None:
    params = default_registry().tool_params()
    names = [p["name"] for p in params]
    assert names == sorted(names), "tool order must be stable for prompt caching"
    for p in params:
        assert p["strict"] is True
        assert p["eager_input_streaming"] is True
        assert p["description"]
        for node in _walk(p["input_schema"]):
            assert "title" not in node and "default" not in node and "minimum" not in node
            if node.get("type") == "object":
                assert node["additionalProperties"] is False


def test_control_words_are_not_tools() -> None:
    names = {p["name"] for p in default_registry().tool_params()}
    assert "assistant_confirm" not in names
    assert "assistant_cancel" not in names
    assert "media_play" in names and "system_open_app" in names


def test_clean_schema_adds_required_and_closes_objects() -> None:
    out = _clean_schema(
        {"type": "object", "title": "X", "properties": {"a": {"type": "integer", "minimum": 0}}}
    )
    assert out == {
        "type": "object",
        "properties": {"a": {"type": "integer"}},
        "additionalProperties": False,
        "required": [],
    }


async def test_dry_run_records_and_does_nothing() -> None:
    reg = default_registry()
    ctx = SkillContext(dry_run=True)
    result = await reg.get(Intent.OPEN_APP).run({"app": "Safari"}, ctx)
    assert result.ok
    assert [(c.intent, c.args) for c in ctx.calls] == [(Intent.OPEN_APP, {"app": "Safari"})]


async def test_bad_args_are_rejected_without_running() -> None:
    reg = default_registry()
    ctx = SkillContext(dry_run=True)
    result = await reg.get(Intent.VOLUME_SET).run({"level": "loud", "extra": 1}, ctx)
    assert not result.ok
    assert ctx.calls == []


async def test_handler_errors_become_spoken_apology() -> None:
    from tommy.skills.base import NoArgs, Skill

    async def boom(_: Any, __: SkillContext) -> SkillResult:
        raise RuntimeError("nope")

    skill = Skill(Intent.PAUSE, "Pause.", NoArgs, boom)
    result = await skill.run({}, SkillContext())
    assert not result.ok
    assert "didn't work" in result.speech


def test_open_app_is_safe_tier() -> None:
    assert default_registry().get(Intent.OPEN_APP).tier is Tier.SAFE


async def test_open_app_with_a_website_opens_the_site(monkeypatch: Any) -> None:
    from tommy.skills import macos

    opened: list[str] = []

    async def fake_open_url(url: str, browser: str = "") -> None:
        opened.append(url)

    monkeypatch.setattr(macos, "open_url", fake_open_url)
    result = (
        await default_registry().get(Intent.OPEN_APP).run({"app": "linkedin.com"}, SkillContext())
    )
    assert result.ok and opened == ["linkedin.com"]
