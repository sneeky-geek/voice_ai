# ADR 0009: Local LLM by default: Qwen3.5 4B via Ollama

- **Status:** Accepted (supersedes the "Claude by default" part of ADR 0008)
- **Date:** 2026-12-15

## Context
ADR 0008 sent every command the fast path can't handle to Claude. That costs about
1–2 cents per command and is billed separately from a Claude subscription. Most of
these commands only need the model to pick one of ~15 skills and fill in a few
arguments, which small open models now do well. The user already runs Ollama.
The Mac has 16 GB of memory, shared with Tommy's speech models (~2 GB) and Chrome.

## Decision
Default to a local model served by Ollama (`tommy/brain/local.py`), with Claude kept
as an option (`--llm claude`). Model: **`qwen3.5:4b`**.

Measured on the 85-case eval set (travel skipped), same prompt, same machine:

| Model | Correct | Action p50 / p95 | Memory (loaded) |
|---|---|---|---|
| gemma4:e4b | 72–74 / 85 (85–87%) | 0.6 s / 2.2 s | 13 GB |
| **qwen3.5:4b** | **77 / 85 (90.6%)** | 1.5 s / 2.5 s | **7.4 GB** |

Gemma is faster to start an action but used 13 of 16 GB and pushed the Mac into heavy
swap, which would slow speech recognition and the whole system. Qwen is more accurate
and leaves room for everything else.

Design choices for speed on a laptop:
- **One model call per command.** When the model calls a skill, Tommy speaks the skill's
  own confirmation instead of a second model call to phrase one. A second call only
  happens to correct an invalid tool call.
- **Prompt reuse.** The warm-up sends the real instructions and tools with the same
  options as every request, so Ollama keeps them processed (~5 s on a cold prompt,
  ~0.2 s after).
- **Thinking off, temperature 0.** Arguments are validated by the skill's pydantic model.
- **No internet.** Current facts (weather, scores) open a Google search instead of
  being guessed. The time goes at the end of the newest message, not the start,
  because small models tended to read a leading timestamp back to the user.

## Alternatives considered
- **Claude Opus 5.5 by default:** the most accurate on vague requests, ~1–2¢ per command.
  Still available with `--llm claude`.
- **gemma4:e4b:** see the table: memory use too high for 16 GB.
- **MLX in-process (mlx-lm):** no extra app, but the user already runs Ollama and it
  makes switching models a one-word change.

## Consequences
- Normal use is free and works offline.
- The LLM path misses the PLAN.md target (p95 < 1.2 s end of speech to first audio):
  Qwen writes ~25 tokens/s on the M3, so a tool call takes ~1–1.5 s. The fast path
  (about 70% of commands) is unaffected.
- No spoken weather or news until a free data source is added.
