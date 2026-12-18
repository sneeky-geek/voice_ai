# ADR 0018: Tommy keeps timers itself

- **Status:** Accepted (replaces point 6 of ADR 0017)
- **Date:** 2026-12-18

## Context
Timers went to the Mac's Clock app through a "Tommy Timer" shortcut. Clock offers Shortcuts
a way to start a timer but none to stop or change one. In a live session the user said
"make it eight minutes" and got a second timer, while Tommy claimed the first was removed.
Clock's timers also have no names, and the shortcut needed a fiddly manual fix after import.

## Decision
1. Tommy keeps every timer itself: an asyncio task, plus a row in the notes database
   (`timers` table) so a restart doesn't lose it.
2. New actions: `timer_cancel` (latest, by name, or all) and `timer_show` (time left).
   Rules handle the common phrasings without the model.
3. `timer_set` replaces the latest timer, instead of adding one, when the user says it's a
   change ("make it", "I meant", "change the pasta timer") or within a minute of the timer
   starting. "Another" or "also" always adds one. All three brains already send
   `timer_set` for corrections, so this needs no retraining to work.
4. When one ends: a macOS notification with a chime, and Tommy says which timer it was.
5. The shortcut, its generator script and the Clock code are removed.

## Consequences
- Timers can be listed, changed and cancelled by voice.
- They don't ring while Tommy is closed; on start it restarts the ones still running and
  mentions any that ended in the last 15 minutes.
- No countdown on screen; "how long is left?" answers instead.
- The fine-tuned model learns `timer_cancel` and `timer_show` in round three.
- Windows needs only a different notification call.
