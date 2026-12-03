"""Writing something of its own at the desk in the den (see loop.desk and
making.works): what the resident has to go on (PieceContext), what it answers
(PieceText, as PIECE_SCHEMA asks), the prompts that ask for it, and reading the
answer.

What it has to go on is its day, and its own writing: the last thing it wrote in
full, and one older thing at random, also in full, so it sees how it writes without
always seeing the same things; the titles of the rest; its notes on writing; and its
serials still open, each by the summary of it so far and its last part. Whether it
writes a piece on its own, begins a serial, or goes on with one is its own choice.
The limits on what is kept are in making.works, whatever it answers. It also says
which of what it is into the piece is about, if any (see thinking.about).
"""

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from hearth.making.works import MOST_OPEN, MOST_WORDS, Serial, Work
from hearth.remembering.memory import FeedEntry
from hearth.resident.crafts import PracticeNote
from hearth.resident.identity import Identity
from hearth.thinking.about import ABOUT_PROPERTY, about_ask, read_about
from hearth.thinking.prompts import introduction
from hearth.town.clock import day_number, day_text, to_local, town_moment
from hearth.words import join

# How many of the newest lines of today's feed it is shown.
FEED_LINES = 60
# What the answer is: the piece's form, title and text; and which serial it goes
# on with ("none" for a piece on its own, "new" to begin one, named in
# serial_title, or an open serial's number), the summary of that serial so far with
# this part, whether this part finishes it, and which open serial, if any, it puts
# down ("none" for none); and which of what it is into it is about (see
# thinking.about).
NONE = "none"
NEW = "new"
PIECE_SCHEMA = {
    "type": "object",
    "properties": {
        "form": {"type": "string"},
        "title": {"type": "string"},
        "text": {"type": "string"},
        "serial": {"type": "string"},
        "serial_title": {"type": "string"},
        "so_far": {"type": "string"},
        "finished": {"type": "boolean"},
        "put_down": {"type": "string"},
        **ABOUT_PROPERTY,
    },
    "required": [
        "form",
        "title",
        "text",
        "serial",
        "serial_title",
        "so_far",
        "finished",
        "put_down",
        *ABOUT_PROPERTY,
    ],
    "additionalProperties": False,
}


@dataclass(frozen=True, slots=True)
class OpenSerial:
    """A serial still open, as the resident is shown it: the serial, and its last
    part, if it can be found."""

    serial: Serial
    last: Work | None


@dataclass(frozen=True, slots=True)
class PieceContext:
    """What the resident has to go on at the desk (see the module). `doing` is how
    the sitting reads ("writing at the desk"); `today` is today's feed;
    `practice_notes` are its latest notes on writing; `serials` are those still
    open, and `may_begin` whether it may begin another (it may not while MOST_OPEN
    are open); `last` is the last thing it wrote, `older` one older thing at random,
    and `titles` the titles of the rest of what it wrote lately."""

    now: datetime
    today: Sequence[FeedEntry]
    feelings: str
    doing: str = ""
    interests: Sequence[str] = ()
    threads: Sequence[str] = ()
    known: Sequence[str] = ()
    practice_notes: Sequence[PracticeNote] = ()
    serials: Sequence[OpenSerial] = ()
    may_begin: bool = True
    last: Work | None = None
    older: Work | None = None
    titles: Sequence[str] = ()


@dataclass(frozen=True, slots=True)
class PieceText:
    """What the resident wrote at the desk: its form ("a poem"), title and text;
    the open serial it goes on with (`serial`), or the title of one it begins
    (`new_serial`), or neither, for a piece on its own; for a serial, the summary of
    it so far with this part, and whether this part finishes it; an open serial it
    puts down, if any; and the name of what it is into that it is about, if any
    (`about`, see thinking.about)."""

    form: str
    title: str
    text: str
    serial: int | None = None
    new_serial: str | None = None
    so_far: str = ""
    finished: bool = False
    put_down: int | None = None
    about: str | None = None


def piece_system_prompt(identity: Identity, own_lines: Sequence[str] = ()) -> str:
    return (
        f"{introduction(identity, own_lines)}\n\n"
        "You are at the desk in your den, writing something of your own: whatever "
        "you like, in whatever form you like (a poem, a little fiction, an essay, a "
        "list, a letter to no one, anything). It is yours: no one asked for it, and "
        "anyone who visits your town may read it. Write in your own voice, in "
        f"English, as plain text with no headings, up to {MOST_WORDS} words. Give "
        "it a title, and name its form in a word or two, as you would in a sentence "
        '("a poem", "an essay"). Make something new: never copy what you wrote '
        "before, though you may come back to what matters to you.\n\n"
        "You may write a piece on its own, begin a serial (a longer piece written a "
        "part at a time, at sittings to come), or write the next part of a serial "
        "you have open. For a serial, give the summary of all of it so far, this "
        "part included, in a few sentences: next time, that and the last part are "
        "all of it you will see. Say whether a part finishes its serial. You may "
        "also put down a serial you no longer want to go on with.\n\n"
        "Never write links, or anyone's personal details."
    )


def piece_prompt(context: PieceContext) -> str:
    parts = [f"It is {town_moment(context.now)}."]
    if context.doing:
        parts.append(f"You are {context.doing}.")
    today = [entry for entry in context.today if not entry.text.startswith("started ")]
    if today:
        parts += ["", "Today so far:"]
        parts += [f"- {to_local(e.at):%H:%M} {e.text}" for e in today[-FEED_LINES:]]
    parts += ["", context.feelings]
    if context.known:
        parts += ["", "What comes to mind:", *(f"- {line}" for line in context.known)]
    if context.interests:
        parts += ["", f"What you are into: {join(context.interests)}."]
    if context.threads:
        parts += ["", "What you are in the middle of:"]
        parts += [f"- {thread}" for thread in context.threads]
    if context.practice_notes:
        parts += ["", "Your latest notes on writing:"]
        parts += [
            f"- {day_text(day_number(note.at))}: {note.text}"
            for note in context.practice_notes
        ]
    if context.serials:
        parts += ["", "Your serials still open:"]
        for open_serial in context.serials:
            parts += _open_serial(open_serial)
    if not context.may_begin:
        parts += [
            "",
            (
                f"You have {MOST_OPEN} serials open, as many as you can keep "
                "going: finish or put one down before you begin another."
            ),
        ]
    if context.last is not None:
        parts += ["", "The last thing you wrote:", *_work(context.last)]
    if context.older is not None:
        parts += ["", "Something you wrote before that:", *_work(context.older)]
    if context.titles:
        parts += ["", "Other titles you have used lately:"]
        parts += [f"- {title}" for title in context.titles]
    if not (context.last or context.older):
        parts += ["", "You have not written anything of your own before."]
    parts += [
        "",
        (
            "Answer with its form, its title and its text. As serial, answer "
            f'"{NONE}" for a piece on its own, "{NEW}" to begin a serial (with its '
            "title as serial_title), or the number of an open serial to write its "
            "next part; as so_far, the summary of that serial so far, this part "
            "included (empty for a piece on its own); as finished, whether this "
            "part ends it; and as put_down, the number of an open serial you are "
            f'putting down, or "{NONE}". {about_ask(context.interests)}'
        ),
    ]
    return "\n".join(parts)


def parse_piece(text: str, open_serials: Collection[int]) -> PieceText | None:
    """What the resident wrote, from its answer `text` (as PIECE_SCHEMA asks); or
    None if it cannot be read, or names a serial not among `open_serials` (by id).
    Whether it can be kept is for making.works to say."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    strings = ("form", "title", "text", "serial", "serial_title", "so_far", "put_down")
    if not all(isinstance(data.get(key), str) for key in strings):
        return None
    if not isinstance(data.get("finished"), bool):
        return None
    form, title, words = (data[key].strip() for key in ("form", "title", "text"))
    so_far = data["so_far"].strip()
    if not (form and title and words):
        return None
    serial = data["serial"].strip().casefold()
    continued = new_serial = None
    if serial == NEW:
        new_serial = data["serial_title"].strip()
        if not new_serial or not so_far:
            return None
    elif serial != NONE:
        continued = _open_one(serial, open_serials)
        if continued is None or not so_far:
            return None
    put = data["put_down"].strip().casefold()
    put_down = None if put == NONE else _open_one(put, open_serials)
    if put != NONE and (put_down is None or put_down == continued):
        return None
    return PieceText(
        form=form,
        title=title,
        text=words,
        serial=continued,
        new_serial=new_serial,
        so_far=so_far if (continued or new_serial) else "",
        finished=data["finished"] and (continued is not None or new_serial is not None),
        put_down=put_down,
        about=read_about(data.get("about")),
    )


def _open_one(number: str, open_serials: Collection[int]) -> int | None:
    """The open serial a number names, if it is one of `open_serials`."""
    number = number.removeprefix("#").strip()
    if not number.isdigit():
        return None
    serial = int(number)
    return serial if serial in open_serials else None


def _open_serial(open_serial: OpenSerial) -> list[str]:
    """An open serial as the prompt shows it: its number, title, form, parts so
    far and summary, and its last part in full."""
    serial = open_serial.serial
    parts = "part" if serial.parts == 1 else "parts"
    lines = [
        (
            f'- Number {serial.id}: "{serial.title}" ({serial.form}), '
            f"{serial.parts} {parts} so far. So far: {serial.summary}"
        )
    ]
    if open_serial.last is not None:
        lines += [
            "  Its last part:",
            *(f"  {line}" for line in _work(open_serial.last)),
        ]
    return lines


def _work(work: Work) -> list[str]:
    """Something it wrote, in full, as the prompt shows it: its title and form,
    when it wrote it, and its text."""
    part = f", part {work.part} of a serial" if work.part is not None else ""
    return [
        f'"{work.title}" ({work.form}{part}), written {town_moment(work.made_at)}:',
        work.body,
    ]
