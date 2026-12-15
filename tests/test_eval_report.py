"""Audio eval summary, Markdown report and regression gate."""

from typing import Any

from tommy.eval.report import AudioResult, regressions, render_markdown, summarize


def result(**kw: Any) -> AudioResult:
    base: dict[str, Any] = dict(
        id="c1", text="open chrome", expected="system.open_app", condition="clean",
        source="synthetic:am_michael@1.0", heard="open chrome", ref_words=2,
        eot_ms=250.0, stt_ms=110.0, path="fast", got="system.open_app", correct=True,
        action_ms=2.0, first_audio_ms=180.0,
    )  # fmt: skip
    return AudioResult(**{**base, **kw})


def test_to_action_needs_every_stage() -> None:
    assert result().to_action_ms == 362.0
    assert result(stt_ms=None).to_action_ms is None


def test_summary_groups_and_slos() -> None:
    rs = [
        result(),
        result(id="c2", condition="noise", word_errors=1, correct=False, got="web.search"),
        result(id="c3", path="llm", expected="media.play", got="media.play"),
    ]
    s = summarize(rs)
    assert s["overall"]["n"] == 3
    assert s["overall"]["accuracy"] == round(2 / 3, 4)
    assert s["conditions"]["noise"]["wer"] == 0.5
    assert s["conditions"]["clean"]["wer"] == 0.0
    assert s["paths"]["fast"]["share"] == round(2 / 3, 3)
    assert s["slos"]["wer_clean"]["met"] is True
    assert s["slos"]["accuracy"]["met"] is False
    assert s["slos"]["llm_to_first_audio_p95_ms"]["value"] == 540.0


def test_markdown_lists_wrong_cases() -> None:
    rs = [result(), result(id="c2", heard="open crown", correct=False, got="web.search")]
    md = render_markdown(summarize(rs), {"when": "now", "model": "x"}, [rs[1]])
    assert "open crown" in md
    assert "| clean |" in md


def test_no_regression_against_itself() -> None:
    s = summarize([result(), result(id="c2")])
    assert regressions(s, s) == []


def test_regressions_flag_accuracy_wer_latency_and_cut_offs() -> None:
    base = summarize([result(), result(id="c2")])
    worse = summarize([
        result(correct=False, word_errors=1, cut_off=True),
        result(id="c2", eot_ms=900.0),
    ])  # fmt: skip
    problems = " ".join(regressions(worse, base))
    for what in ("accuracy", "word error rate", "eot_p95_ms", "cut off"):
        assert what in problems
