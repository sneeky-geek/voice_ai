# ADR 0017: Notes in Tommy, reminders and timers in the Mac's apps

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
The user wants notes, points and reminders by voice with minimal delay, understood by the
language model, with reminders and timers in the Mac's own apps.

## Decision
1. **The model decides, code does the exact work.** Six actions: add a note, add to a list,
   add a reminder, show, remove, take notes.
2. **Notes are saved in the user's own words.** The model gives only the first few words and
   code copies the rest from the transcript. Long notes cost no extra time and can't be
   reworded.
3. **Code works out dates** (`tommy/when.py`) and says them back. It asks if unsure.
4. **Notes and lists** are in SQLite on this Mac. Removing only hides an entry.
5. **Reminders** go to the Reminders app through AppleScript, after Tommy has answered.
   If saving fails, Tommy says so.
6. *(Replaced by ADR 0018: Tommy keeps timers itself.)* **Timers** go to the Clock app through a shortcut the user adds once; Clock offers no
   other way in. Without it, or if it fails, Tommy runs the timer itself. The
   generated shortcut loses the timer length on import, so the user sets that field once.
7. **"Take notes"** saves each sentence without the model until the user says "done".

Rejected: EventKit for reminders. It needs a signed app with its own permission text; worth
revisiting when Tommy ships as an app.

## Consequences
- Reminders and timers work with Tommy closed. Reminders reach the user's other devices if
  they sync through iCloud, so unlike notes they may leave the Mac.
- Reading reminders aloud takes about a second.
- Clock timers have no names, so Tommy says the name when one ends, if it is running.
- The fine-tuned model must be retrained before it can use these actions.
- Windows and Android need their own version of `tommy/skills/reminders.py`.
