"""The Mac's own Reminders and Clock apps.

Reminders is scripted with AppleScript: about 0.2 s once the app is running, several
seconds the first time. Clock can't be scripted, but offers "Start Timer" to the Shortcuts
app, so timers go through a small shortcut the user adds once (README, "Mac timers").
All text is passed as arguments, never pasted into the script.
"""

from __future__ import annotations

import datetime as dt
import tempfile
from dataclasses import dataclass
from pathlib import Path

from tommy.skills import macos

TIMER_SHORTCUT = "Tommy Timer"
_broken = False  # the shortcut failed once: a faulty one asks questions on screen
SLOW_START_S = 30.0  # the first call opens the Reminders app

# The date is set piece by piece: AppleScript reads date strings by the Mac's region.
_ADD = """
on run argv
  set d to current date
  set day of d to 1
  set year of d to (item 2 of argv) as integer
  set month of d to (item 3 of argv) as integer
  set day of d to (item 4 of argv) as integer
  set time of d to (item 5 of argv) as integer
  tell application "Reminders"
    make new reminder with properties {name:(item 1 of argv), due date:d, remind me date:d}
  end tell
  return "ok"
end run
"""
_OPEN = """
set out to ""
tell application "Reminders"
  set {names, dues} to {name, due date} of (reminders whose completed is false)
end tell
repeat with i from 1 to count names
  set d to item i of dues
  if d is missing value then
    set stamp to "-"
  else
    set stamp to ((year of d) as text) & " " & ((month of d as integer) as text) & " " & ¬
      ((day of d) as text) & " " & ((time of d) as text)
  end if
  set out to out & stamp & tab & (item i of names) & linefeed
end repeat
return out
"""
_COMPLETE = """
on run argv
  tell application "Reminders"
    set found to (reminders whose completed is false and name is (item 1 of argv))
    if (count found) is 0 then return "none"
    set completed of (item 1 of found) to true
  end tell
  return "ok"
end run
"""


@dataclass(frozen=True)
class Reminder:
    name: str
    due: dt.datetime | None


async def add(task: str, due: dt.datetime) -> None:
    seconds = due.hour * 3600 + due.minute * 60
    args = [task, str(due.year), str(due.month), str(due.day), str(seconds)]
    await macos.run("osascript", "-e", _ADD, *args, timeout=SLOW_START_S)


async def unfinished() -> list[Reminder]:
    """Soonest first; those without a date last."""
    out = await macos.run("osascript", "-e", _OPEN, timeout=SLOW_START_S)
    found = []
    for line in out.splitlines():
        stamp, tab, name = line.partition("\t")
        if not tab:
            continue
        due = None
        if stamp.strip() != "-":
            year, month, day, seconds = (int(x) for x in stamp.split())
            due = dt.datetime(year, month, day) + dt.timedelta(seconds=seconds)
        found.append(Reminder(name, due))
    return sorted(found, key=lambda r: r.due or dt.datetime.max)


async def complete(name: str) -> bool:
    """Tick it off (not delete), so it can be brought back."""
    return await macos.run("osascript", "-e", _COMPLETE, name, timeout=SLOW_START_S) == "ok"


async def start_clock_timer(seconds: int) -> bool:
    """Start a timer in the Clock app. False if the shortcut isn't installed or failed before."""
    global _broken
    if _broken or TIMER_SHORTCUT not in (await macos.run("shortcuts", "list")).splitlines():
        return False
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        f.write(str(seconds))
    try:
        await macos.run("shortcuts", "run", TIMER_SHORTCUT, "--input-path", f.name, timeout=20.0)
    except Exception:
        _broken = True
        raise
    finally:
        Path(f.name).unlink(missing_ok=True)
    return True
