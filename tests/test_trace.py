from tommy.config import DEFAULT_BUDGETS, Settings
from tommy.telemetry.trace import SpanBudget, Stage, TurnPath, TurnTrace

MS = 1_000_000  # nanoseconds per millisecond


def test_duration_between_marks() -> None:
    trace = TurnTrace()
    trace.mark(Stage.USER_STOPPED, at_ns=0)
    trace.mark(Stage.STT_FINAL, at_ns=120 * MS)
    assert trace.duration_ms(Stage.USER_STOPPED, Stage.STT_FINAL) == 120.0


def test_missing_mark_gives_none() -> None:
    trace = TurnTrace()
    trace.mark(Stage.USER_STOPPED)
    assert trace.duration_ms(Stage.USER_STOPPED, Stage.STT_FINAL) is None


def test_mark_defaults_to_now_and_is_monotonic() -> None:
    trace = TurnTrace()
    trace.mark(Stage.USER_STOPPED)
    trace.mark(Stage.TURN_DETECTED)
    duration = trace.duration_ms(Stage.USER_STOPPED, Stage.TURN_DETECTED)
    assert duration is not None and duration >= 0


def test_budget_flags_slow_span() -> None:
    budget = SpanBudget(name="stt", start=Stage.TURN_DETECTED, end=Stage.STT_FINAL, budget_ms=150)
    trace = TurnTrace()
    trace.mark(Stage.TURN_DETECTED, at_ns=0)
    trace.mark(Stage.STT_FINAL, at_ns=200 * MS)
    [result] = trace.check([budget])
    assert result.over_budget
    assert result.duration_ms == 200.0


def test_path_specific_budget_is_skipped_on_other_path() -> None:
    trace = TurnTrace(path=TurnPath.FAST)
    trace.mark(Stage.ROUTED, at_ns=0)
    trace.mark(Stage.LLM_FIRST_TOKEN, at_ns=900 * MS)
    names = {r.name for r in trace.check(DEFAULT_BUDGETS)}
    assert "llm_ttft" not in names


def test_fast_path_end_to_end_within_budget() -> None:
    trace = TurnTrace(path=TurnPath.FAST)
    trace.mark(Stage.USER_STOPPED, at_ns=0)
    trace.mark(Stage.TURN_DETECTED, at_ns=250 * MS)
    trace.mark(Stage.STT_FINAL, at_ns=350 * MS)
    trace.mark(Stage.ROUTED, at_ns=355 * MS)
    trace.mark(Stage.ACTION_STARTED, at_ns=420 * MS)
    results = {r.name: r for r in trace.check(DEFAULT_BUDGETS)}
    assert set(results) == {"end_of_turn", "stt", "router", "e2e_fast"}
    assert not any(r.over_budget for r in results.values())


def test_to_dict_is_json_friendly() -> None:
    trace = TurnTrace(turn_id="abc", path=TurnPath.LLM)
    trace.mark(Stage.ROUTED, at_ns=0)
    trace.mark(Stage.LLM_FIRST_TOKEN, at_ns=600 * MS)
    out = trace.to_dict(DEFAULT_BUDGETS)
    assert out == {
        "turn_id": "abc",
        "path": "llm",
        "spans": {"llm_ttft": {"ms": 600.0, "budget_ms": 500, "over": True}},
    }


def test_frame_samples_matches_openwakeword() -> None:
    assert Settings().frame_samples == 1280
