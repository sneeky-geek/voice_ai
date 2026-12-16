# ADR 0015: Conversation quality with a small local model

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
In the first long conversation Tommy repeated old actions when told "okay", couldn't tell
the time, did half of two-part requests and made excuses when corrected. The eval showed
92% because it only tested single commands. The same session as a test scored 62%.

## Decision
1. **Test conversations.** `evals/conversations.yaml` holds multi-turn conversations,
   including the real session; `evals/run_conversations.py` runs the real skills against a
   pretend Mac. Conversations marked "held out" must not be used to tune the prompt.
2. **Keep easy things away from the model.** Time and date, well-known websites and two
   clear commands joined by "and" run as rules. "Okay", "cool", "got it" get no reply,
   unless Tommy just asked something; then "yes" goes to the model.
3. **"I can't do that" is a tool** (`assistant_unsupported`). Small models pick the nearest
   tool when none fits, and instructions alone didn't stop it.
4. **The prompt is a decision list** (act, answer, search, correct, ask, refuse).
5. **Interrupting keeps the conversation**; only the unfinished turn is replaced. History is
   limited to 12 turns.

## Consequences
- 30/48 to 46/48 turns on the first set; 71/75 (95%) with the held-out ones.
- A 4B model still picks wrong actions at times ("turn off the lights" mutes the Mac).
- Rules need upkeep: new websites go in `tommy/skills/sites.py`.
