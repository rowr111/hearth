"""Writing something of its own at the desk: shown its day, its last piece and one
older at random in full, the rest's titles, its notes on writing and open serials, it
writes a piece on its own, or begins or goes on with a serial, as it chooses.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from hearth.making.works import MOST_OPEN, MOST_WORDS, Serial, Work
from hearth.remembering.memory import FeedEntry
from hearth.resident.crafts import PracticeNote
from hearth.resident.identity import Identity
from hearth.thinking.about import ABOUT_PROPERTY, about_ask, read_about
from hearth.thinking.answers import (
    BOOLEAN,
    NONE,
    STRING,
    json_object,
    object_schema,
    texts,
)
from hearth.thinking.prompts import bulleted, day_lines, introduction
from hearth.town.clock import town_moment

# The serial it goes on with is NONE, NEW (named in serial_title) or an open one's
# number; the one it puts down is an open one's number, or NONE.
NEW = "new"
PIECE_SCHEMA = object_schema(
    {
        "form": STRING,
        "title": STRING,
        "text": STRING,
        "serial": STRING,
        "serial_title": STRING,
        "so_far": STRING,
        "finished": BOOLEAN,
        "put_down": STRING,
        **ABOUT_PROPERTY,
    }
)


@dataclass(frozen=True, slots=True)
class OpenSerial:
    """A serial still open, as the resident is shown it: the serial, and its last
    part, if it can be found."""

    serial: Serial
    last: Work | None


@dataclass(frozen=True, slots=True)
class PieceContext:
    """What the resident has to go on at the desk: `doing`, how the sitting reads;
    `today`'s feed; its latest `practice_notes` on writing; its open `serials`, and
    whether it `may_begin` another (not while MOST_OPEN are open); its `last` piece,
    an `older` one at random, and the `titles` of the rest lately."""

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
    """What it wrote at the desk: its form ("a poem"), title and text; the `serial` it
    goes on with, or the `new_serial` it begins, or neither; a serial's summary so far
    and whether this part finishes it; any open serial it puts down; and the interest
    it is `about`, if any."""

    form: str
    title: str
    text: str
    serial: int | None = None
    new_serial: str | None = None
    so_far: str = ""
    finished: bool = False
    put_down: int | None = None
    about: str | None = None


def piece_system_prompt(identity: Identity, lines: Sequence[str] = ()) -> str:
    return (
        f"{introduction(identity, lines)}\n\n"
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
    parts = day_lines(context, "writing")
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
    parts += bulleted("Other titles you have used lately:", context.titles)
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
    data = json_object(text, "piece")
    if data is None:
        return None
    said = texts(
        data, "form", "title", "text", "serial", "serial_title", "so_far", "put_down"
    )
    if said is None or not isinstance(data.get("finished"), bool):
        return None
    form, title, words, serial, serial_title, so_far, put = said
    if not (form and title and words):
        return None
    serial = serial.casefold()
    continued = new_serial = None
    if serial == NEW:
        new_serial = serial_title
        if not new_serial or not so_far:
            return None
    elif serial != NONE:
        continued = _open_one(serial, open_serials)
        if continued is None or not so_far:
            return None
    put = put.casefold()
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
    if not number.isdecimal():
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
