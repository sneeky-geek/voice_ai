# ADR 0020: Session memory kept by code: "Now:", "Earlier:" and an action log

- **Status:** Accepted
- **Date:** 2026-12-19

## Context
The models only knew what was in the conversation text. Qwen keeps 6 to 12 turns and drops
the older half at once; every model forgets everything after 5 quiet minutes. So "pause
it", "cancel the timer" or "what was that song earlier?" failed once the turn that started
them was gone, and a small model had to dig facts out of long text.

## Decision
1. **An action log.** Every skill that does something records what Tommy said about it and
   what the user said (`actions` table in notes.db). Reading and talking aren't logged.
2. **"Now:"**: a line built by code from live state (Spotify's current song, running timers,
   lists, note taking), added to each new user message, e.g. "Now: Spotify playing Hum by
   The Weeknd; pasta timer, 9 minutes left; shopping list: coffee, oats." It goes on the
   newest message only and is never changed later, so Ollama still reuses earlier work.
3. **"Earlier:"**: what Tommy did in the last 3 hours before the first message the model
   sees, from the log. Added only when the start of the conversation changes anyway (old
   turns dropped, or a new conversation after 5 quiet minutes): keep the facts, drop the chat.
4. **`assistant_history`**: a new action that searches the log ("what was that song you
   played earlier?"), with rules for the common phrasings. Looks back a week.
5. The fine-tuned model is trained on the same "Now:" line and the new action; both are
   built in `tommy/session.py` so the app and training can't drift apart.

## Consequences
- About 20–40 extra words per message.
- Answers about the past come from facts, never from the model's memory.
- The log grows by a row per action (tiny); nothing leaves the Mac.
