"""Notes and lists (kept by Tommy) and reminders (in the Mac's Reminders app)."""

from __future__ import annotations

import datetime as dt
import re
from typing import Literal

from pydantic import Field

from tommy.intents import Intent
from tommy.notes import Note
from tommy.skills import reminders
from tommy.skills.base import (
    NoArgs,
    Skill,
    SkillArgs,
    SkillContext,
    SkillResult,
    TakingNotes,
)
from tommy.spoken_numbers import parse_number
from tommy.when import parse_when, say_when

READ_ALOUD = 4  # more than this is tiring to listen to

What = Literal["notes", "list", "reminders"]


class NoteArgs(SkillArgs):
    starts_with: str = Field(
        description="Only the first three or four words of the note itself, exactly as the "
        "user said them. The rest is filled in automatically."
    )


class ListArgs(SkillArgs):
    items: str = Field(description="What to add, e.g. 'milk and eggs'")
    list: str = Field(description="Which list, e.g. 'shopping' or 'to do'")


class ReminderArgs(SkillArgs):
    task: str = Field(description="What to remind them about, e.g. 'call the bank'")
    when: str | None = Field(
        default=None,
        description="The day and time in the user's own words, e.g. 'tomorrow at 5'. Leave "
        "out if they didn't say.",
    )


class ShowArgs(SkillArgs):
    what: What
    about: str | None = Field(
        default=None, description="The list's name, or a word or two to look for in the notes"
    )


class RemoveArgs(SkillArgs):
    what: What
    about: str | None = Field(
        default=None, description="Words from the entry. Leave out for the one just added"
    )


def own_words(heard: str, starts_with: str) -> str:
    """The user's sentence from ``starts_with`` on; all of it if those words aren't there."""
    said = list(re.finditer(r"[\w']+", heard))
    want = [w.lower() for w in re.findall(r"[\w']+", starts_with)]
    words = [m[0].lower() for m in said]
    for i in range(len(words) - len(want) + 1):
        if want and words[i : i + len(want)] == want:
            heard = heard[said[i].start() :]
            break
    text = heard.strip().rstrip(".,")
    return text[:1].upper() + text[1:]


def _list_name(spoken: str) -> str:
    name = re.sub(r"^(?:my|the|our) | list$", "", spoken.lower().strip()).replace("-", " ")
    return {"grocery": "shopping", "groceries": "shopping", "todo": "to do"}.get(name, name)


def _read(entries: list[str]) -> str:
    if len(entries) == 1:
        return f"{entries[0]}."
    rest = len(entries) - READ_ALOUD
    shown = entries[:READ_ALOUD]
    if rest > 0:
        return ". ".join([*shown, f"And {rest} more"]) + "."
    return ". ".join(shown) + "."


async def add_note(args: NoteArgs, ctx: SkillContext) -> SkillResult:
    text = own_words(ctx.heard or args.starts_with, args.starts_with)
    if text.endswith("?"):  # "Could you note down my parking spot?": nothing to write yet
        return SkillResult("Sure. What should I write down?", ok=False, detail=text)
    ctx.notes.add(text)
    ctx.last_added = ("notes", text)
    return SkillResult("Noted.", detail=text)


async def add_to_list(args: ListArgs, ctx: SkillContext) -> SkillResult:
    name = _list_name(args.list)
    items = [i.strip() for i in re.split(r",| and ", args.items) if i.strip()]
    if not items or not name:
        return SkillResult("What should I add, and to which list?", ok=False)
    for item in items:
        ctx.notes.add(item, name)
    ctx.last_added = ("notes", items[-1])
    return SkillResult(f"Added {' and '.join(items)}.", detail=f"on the {name} list")


_NOT_A_TIME = {"at", "on", "in", "the", "this", "next", "a", "an", "am", "pm", "o'clock", "of"}


def _words(text: str) -> set[str]:
    """Words as digits where they're numbers: 'eight' and '8' match."""
    out = set()
    for word in re.findall(r"[\w']+", text.lower()):
        n = parse_number(word) if word not in ("a", "an") else None
        out.add(str(int(n)) if n is not None and n == int(n) else word)
    return out


def _said(when: str, heard: str) -> bool:
    """Did the user say any of this time? Models sometimes make one up."""
    return bool((_words(when) - _NOT_A_TIME) & _words(heard))


async def add_reminder(args: ReminderArgs, ctx: SkillContext) -> SkillResult:
    if args.when and ctx.heard and not _said(args.when, ctx.heard):
        args = args.model_copy(update={"when": None})  # a time the user never said
    if not args.when:
        return SkillResult("When should I remind you?")
    now = dt.datetime.now()
    due = parse_when(args.when, now)
    if due is None:
        return SkillResult("Sorry, what day and time was that?", ok=False)
    task = args.task.strip()
    task = task[:1].upper() + task[1:]
    ctx.in_background(reminders.add(task, due), f"Sorry, I couldn't save your reminder: {task}.")
    ctx.last_added = ("reminders", task)
    return SkillResult(f"Okay, {say_when(due, now)}.", detail=task)


async def show(args: ShowArgs, ctx: SkillContext) -> SkillResult:
    if args.what == "reminders":
        now = dt.datetime.now()
        found = [r for r in await reminders.unfinished()
                 if not args.about or args.about.lower() in r.name.lower()]  # fmt: skip
        if not found:
            return SkillResult("You have no reminders.")
        return SkillResult(
            _read([f"{r.name}, {say_when(r.due, now)}" if r.due else r.name for r in found])
        )
    if args.what == "list":
        name = _list_name(args.about or "shopping")
        items = ctx.notes.all(name)
        if not items:
            return SkillResult(f"Your {name} list is empty.")
        return SkillResult(_read([n.text for n in items]))
    notes = ctx.notes.search(args.about) if args.about else ctx.notes.all()
    if not notes:
        about = f" about {args.about}" if args.about else ""
        return SkillResult(f"You have no notes{about}.")
    return SkillResult(_read([n.text for n in notes]))


async def remove(args: RemoveArgs, ctx: SkillContext) -> SkillResult:
    if args.what == "reminders":
        return await _finish_reminder(args.about, ctx)
    if args.about:
        in_lists = args.what == "list"
        found = [n for n in ctx.notes.search(args.about) if bool(n.list) == in_lists]
        note: Note | None = found[0] if found else None
    elif ctx.last_added and ctx.last_added[0] == "reminders":
        return await _finish_reminder(None, ctx)  # "delete that" right after a reminder
    else:
        note = ctx.notes.latest()
    if note is None:
        return SkillResult("I couldn't find that one.", ok=False)
    ctx.notes.remove(note)
    return SkillResult(f"Removed {note.text}.")


async def _finish_reminder(about: str | None, ctx: SkillContext) -> SkillResult:
    if about:
        names = [r.name for r in await reminders.unfinished() if about.lower() in r.name.lower()]
        name = names[0] if names else None
    else:
        name = ctx.last_added[1] if ctx.last_added and ctx.last_added[0] == "reminders" else None
        await ctx.finish_background()  # it may still be on its way to the Reminders app
    if name is None or not await reminders.complete(name):
        return SkillResult("I couldn't find that reminder.", ok=False)
    return SkillResult(f"Ticked off {name}.")


# Words someone uses when they want notes taken. A model sometimes starts note-taking for
# "I'm doing well too", and then everything said is silently written down.
_ASKS_FOR_NOTES = re.compile(
    r"\b(?:notes?|dictat\w*|write|writing|jot|points?|take (?:this |that |it )?down|minutes)\b",
    re.I,
)


async def start_notes(args: NoArgs, ctx: SkillContext) -> SkillResult:
    if ctx.heard and not _ASKS_FOR_NOTES.search(ctx.heard):
        return SkillResult("Sorry, what was that?", ok=False, detail="no sign they asked for notes")
    ctx.taking_notes = TakingNotes()
    return SkillResult("Taking notes. I'll stay quiet until you say done.")


_FINISHED = re.compile(
    r"^(?:ok(?:ay)?[, ]+)?(?:(?:i'?m |we'?re |all )?(?:done|finished)|"
    r"that'?s (?:all|it|everything)|(?:stop|end|finish)(?: taking)?(?: the)? notes?|"
    r"stop|save (?:it|that|them)|thanks?(?: you)?)"
    r"(?:[, ]+(?:thanks?(?: you)?|tommy))*[.!]*$",
    re.I,
)


def take_point(text: str, ctx: SkillContext) -> str | None:
    """While taking notes: save the sentence silently, or finish. None if not taking notes."""
    session = ctx.taking_notes
    if session is None:
        return None
    if not session.active:
        ctx.taking_notes = None
        return None
    if _FINISHED.match(text.strip()):
        ctx.taking_notes = None
        points = f"{session.count} point{'s' if session.count != 1 else ''}"
        return f"Saved {points}." if session.count else "Okay, nothing saved."
    point = own_words(text, "")
    ctx.notes.add(point)
    ctx.last_added = ("notes", point)
    ctx.taking_notes = TakingNotes(session.count + 1)
    return ""


SKILLS = [
    Skill(Intent.NOTE_ADD, "Write down a note: 'note that…', 'jot down…', 'remember that…'. Not "
          "for lists or for anything with a time.", NoteArgs, add_note),
    Skill(Intent.LIST_ADD, "Add things to a named list, such as shopping or to do.",
          ListArgs, add_to_list),
    Skill(Intent.REMINDER_ADD, "Remind the user to do something on a day or at a clock time "
          "('tomorrow at 5', 'on Friday'). Also when they gave no time. For 'in 10 minutes' "
          "use timer_set with a label.", ReminderArgs, add_reminder),
    Skill(Intent.NOTE_SHOW, "Read out the user's notes, one of their lists, or their reminders.",
          ShowArgs, show),
    Skill(Intent.NOTE_REMOVE, "Remove a note or list item, or tick off a reminder: 'delete that "
          "note', 'I've bought the milk', 'I've called the bank'.", RemoveArgs, remove),
    Skill(Intent.NOTE_START, "Start taking notes: 'take notes', 'I want to dictate some points'. "
          "Only when they haven't said the note yet.", NoArgs, start_notes),
]  # fmt: skip
