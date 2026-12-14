# Design: Latency budget and per-turn tracing

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-15 |
| Code | `tommy/telemetry/trace.py`, `tommy/config.py` |

## Problem

Tommy has to feel instant. Latency comes from many stages (end-of-turn detection,
speech-to-text, routing, LLM, text-to-speech), and a regression in any one of them is
invisible unless each stage is timed on every turn.

## Design

A **turn** starts when the user stops talking and ends when Tommy acts or starts
speaking. Each stage records a milestone on a `TurnTrace`:

```
USER_STOPPED ─► TURN_DETECTED ─► STT_FINAL ─► ROUTED ─┬─► ACTION_STARTED              (fast path)
                                                       └─► LLM_FIRST_TOKEN ─► TTS_FIRST_AUDIO  (LLM path)
```

| Stage | Who marks it |
|---|---|
| `WAKE_DETECTED` | Wake word engine |
| `USER_STOPPED` | VAD, back-dated to the last voiced frame (`mark(stage, at_ns=...)`) |
| `TURN_DETECTED` | End-of-turn detector |
| `STT_FINAL` | Speech-to-text, when the final transcript arrives |
| `ROUTED` | Intent router |
| `LLM_FIRST_TOKEN` | LLM client, first streamed token |
| `TTS_FIRST_AUDIO` | Audio output, first chunk played |
| `ACTION_STARTED` | Skill, when the action begins |

Timestamps use `time.perf_counter_ns()`: monotonic, so clock changes can't produce
negative durations.

### Budgets

`SpanBudget(name, start, end, budget_ms, paths)` sets the maximum time between two
milestones. Budgets can apply to one path only (e.g. `llm_ttft` only on the LLM path).
Defaults live in `tommy/config.py` and mirror PLAN.md section 2:

| Span | From → to | Budget | Path |
|---|---|---|---|
| `end_of_turn` | USER_STOPPED → TURN_DETECTED | 300 ms | all |
| `stt` | TURN_DETECTED → STT_FINAL | 150 ms | all |
| `router` | STT_FINAL → ROUTED | 10 ms | all |
| `llm_ttft` | ROUTED → LLM_FIRST_TOKEN | 500 ms | LLM |
| `tts_first_audio` | LLM_FIRST_TOKEN → TTS_FIRST_AUDIO | 150 ms | LLM |
| `e2e_fast` | USER_STOPPED → ACTION_STARTED | 500 ms | fast |
| `e2e_llm` | USER_STOPPED → TTS_FIRST_AUDIO | 1200 ms | LLM |

### Output format

`TurnTrace.to_dict(budgets)` produces one JSON object per turn, written to the structured
log in Phase 1 and aggregated into p50/p95 by the eval harness in Phase 3:

```json
{"turn_id": "3f2a9c1b7d4e", "path": "fast",
 "spans": {"stt": {"ms": 112.4, "budget_ms": 150, "over": false},
           "e2e_fast": {"ms": 431.0, "budget_ms": 500, "over": false}}}
```

## Alternatives considered

- **OpenTelemetry from day one.** Standard, but adds a collector and UI before there is
  anything to trace. The trace format maps directly onto OTel spans, so we can export
  to it later without changing call sites.
- **Logging timestamps ad hoc.** Easy, but no shared vocabulary of stages and no budget checks.
