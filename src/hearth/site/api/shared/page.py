"""What every page's data and every action is made with: the Page, its forms
and moments, and why an action can be refused."""

import functools
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from http import HTTPStatus
from typing import Concatenate

from hearth.languages import ENGLISH
from hearth.mail.people import People, Person
from hearth.resident.identity import Names
from hearth.site.context import PageContext, Viewer, read_only
from hearth.site.translated import Translated
from hearth.site.when import real_when, town_clock, town_when
from hearth.site.words import Words
from hearth.town.clock import Clock, real_clock, real_time, reflection_day, to_local
from hearth.town.mending import HalfMended, Mending

# An id in a form or question: digits, no leading zero, within SQLite's integers.
FORM_ID = re.compile(r"[1-9][0-9]{0,17}")


type Data = dict[str, object]


# What a page asks hearth to do, from the fields it sent: what to say, or Refused.
type Action = Callable[[PageContext, sqlite3.Connection, Mapping[str, str]], Data]


class Refused(Exception):
    """Why hearth will not do what a page asked, with the status to answer."""

    def __init__(self, status: HTTPStatus, said: list[object]) -> None:
        super().__init__(status)
        self.status = status
        self.said = said

    def body(self) -> Data:
        """What the page is answered with."""
        return {"refused": self.said}


def refusal(words: Words, status: HTTPStatus, key: str, **values: object) -> Refused:
    """A refusal saying the wording at "errors.<key>", filled from `values`."""
    return Refused(status, [words.say(f"errors.{key}", **values)])


def form_id(text: str) -> int | None:
    """The id `text` gives, if it is one, written only one way."""
    return int(text) if FORM_ID.fullmatch(text) else None


def status_words(words: Words, status: int) -> str:
    """What a status says: from the wording, or else its English name."""
    key = f"errors.status.{int(status)}"
    return words.say(key) if key in words.entries else f"{HTTPStatus(status).phrase}."


@dataclass(frozen=True)
class Page:
    """What a page is made from: the request's context, the database read-only,
    what was written in the page's language, and the town's now; and what more
    than one part of a page looks up, looked up once."""

    context: PageContext
    conn: sqlite3.Connection
    said: Translated
    now: datetime

    @property
    def words(self) -> Words:
        return self.context.words

    @property
    def names(self) -> Names:
        return self.context.names

    @property
    def viewer(self) -> Viewer:
        return self.context.viewer

    @functools.cached_property
    def friend(self) -> Person | None:
        """The friend logged in at the front door, if their invite stands."""
        friend = self.viewer.friend
        return None if friend is None else People(self.conn).friend(friend)

    @functools.cached_property
    def known(self) -> dict[str, str]:
        """Everyone it knows, by id, by the names the page gives them."""
        return People(self.conn).known(self.names.keeper)

    @functools.cached_property
    def today(self) -> date:
        """The day the diary and the makings count as today."""
        return reflection_day(self.now)

    @functools.cached_property
    def mended(self) -> list[HalfMended]:
        """Everything it has mended, the one mended longest ago first."""
        return Mending(self.conn).mended()

    def moment(self, at: datetime, time_only: bool = False) -> dict[str, str]:
        """A town moment, as town_moment shows it."""
        return town_moment(self.words, at, self.context.clock, time_only)


def page_data[**P](
    context: PageContext,
    make: Callable[Concatenate[Page, P], Data],
    *args: P.args,
    **kwargs: P.kwargs,
) -> Data:
    """The data `make` makes from the page as it is now, with when."""
    with read_only(context) as conn:
        said = Translated(conn, context.language)
        made = make(Page(context, conn, said, context.clock.now()), *args, **kwargs)
    return {"updated": updated(context), **made}


def updated(context: PageContext) -> str:
    """When this was made, in real time, for a page's foot."""
    when = real_when(context.words, real_clock(context.clock).now(), seconds=True)
    return context.words.say("layout.updated", time=when)


def forms(context: PageContext) -> Data:
    """The forms' token, whether they are signed on the owner's device (at the
    front door), and what one says when hearth cannot be reached."""
    return {
        "token": context.token,
        "signs": context.viewer.owner and context.viewer.door,
        "trouble": context.words.say("errors.try_again"),
    }


def listed(heading: str, items: list[object], nothing: str) -> Data:
    """A section that lists things, with what it says when there are none."""
    return {"heading": heading, "items": items, "nothing": nothing}


def written(said: Translated, source: str) -> dict[str, str]:
    """What the resident or the owner wrote, as far as it is translated: marked
    English while it shows as written."""
    shown = {"text": said.text(source)}
    if said.as_written(source):
        shown["lang"] = ENGLISH
    return shown


def town_moment(
    words: Words, moment: datetime, clock: Clock, time_only: bool = False
) -> dict[str, str]:
    """A town moment in full, or its time of day alone, with the real moment it
    was, for machines and the reader's tooltip."""
    real = real_time(clock, moment)
    return {
        "shown": town_clock(words, moment) if time_only else town_when(words, moment),
        "datetime": to_local(real).isoformat(),
        "title": words.say("time.real", when=real_when(words, real)),
    }


def real_moment(words: Words, moment: datetime) -> dict[str, str]:
    """A real moment, as shown and for machines."""
    return {"shown": real_when(words, moment), "datetime": to_local(moment).isoformat()}


def real_moment_of(words: Words, clock: Clock, at: datetime) -> dict[str, str]:
    """A town moment as the real moment it was: the reader lives in real time."""
    return real_moment(words, real_time(clock, at))
