# ADR 0008: Brain = rule-based fast path + Claude Opus 5.5 with tools

- **Status:** Accepted
- **Date:** 2026-12-15

## Context
Tommy has to turn a transcript into the right action quickly. Most commands are short
and predictable ("open chrome", "pause", "volume to 30"); a long tail is vague or needs
knowledge ("play something relaxing", "go to gmail", "will it rain tomorrow"). The LLM
adds 300–500 ms or more, and costs money, on every turn it handles.

## Decision
1. **Fast path** (`tommy/router/rules.py`): ordered regex rules on a normalized
   transcript. A rule fires only when the command is unambiguous; otherwise it returns
   nothing. On the eval set: 59 of 85 commands handled in ~1 ms, 0 wrong.
2. **Claude for the rest** (`tommy/brain/llm.py`): `claude-opus-5-5`, streaming,
   `effort: low` (fast, short answers), every skill exposed as a **strict** tool with
   eager input streaming, plus server-side web search for current facts.
   - Prompt caching on the stable prefix (tools, system prompt, earlier turns).
   - Server-side refusal fallback (`fallbacks: "default"`).
   - Conversation history is append-only and reset after 3 minutes of quiet, so
     "turn it up" after "play coldplay" works and the cache stays valid.
   - Fast-path turns are written into the history too, so follow-ups have context.
3. **Skills** (`tommy/skills/`): one typed pydantic argument model per skill, which
   produces the tool schema and validates every call (from Claude or the router)
   before anything runs. A dry-run mode records calls without acting, for evals.

## Alternatives considered
- **LLM for everything:** simplest, but every "pause" would wait on the network.
- **Small local classifier** (e.g. an embedding model): planned in PLAN.md; deferred
  because the rules already cover the common commands with zero errors. Revisit if
  real-use logs show many simple commands reaching Claude.
- **Local LLM on MLX:** private and free, but much weaker at tool calling and vague
  requests at the latency we need. Possible later as an offline fallback (Phase 6).
- **Claude Haiku 5.5:** about 40x cheaper; selectable with `--model claude-haiku-5-5`.
  Choose by running `evals/run_evals.py` on both.

## Consequences
- Needs an Anthropic sign-in (`ant auth login`) and network for long-tail commands.
- Rules must stay conservative: a wrong fast-path action is worse than a slower right one.
  `tests/test_router.py` checks every eval case never routes wrongly.
- `effort: low` keeps replies short; the booking agent (Phase 4) will use higher effort.
