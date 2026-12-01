"""Views: what the resident thinks of the places, crafts and interests in its life.

A place, craft or interest is on its mind on a day when its own words that day name it
(by the last word of its name, as what it knows is named, see knowledge): in its
diary, a reply or a pin, or, for a craft, a note it made after practicing it. Once one
has been on its mind on ON_MIND_DAYS different days within ON_MIND_WITHIN, reflection
may say what it thinks of it, in one sentence, from what it said about it: given only
how its activities went, a view would be its measurements read back.

A view starts at FIRST_FIRMNESS and grows firmer each day its subject is on its mind
again and it holds: HOLDS_UP_SHARE of the way to 1. Changing its mind starts the new
view at CHANGED_SHARE of the old one's firmness, but never below LAPSES_UNDER, and
keeps the old one, with why. A view
unthought for longer than UNTHOUGHT_AFTER weakens by WEAKENS_BY a day, and lapses once
under LAPSES_UNDER or after LAPSES_AFTER unthought, kept as what it used to think.

Views are never about people or about itself: its own lines and what it has settled
cover those (see character and settled). Each subject holds one view at most, so no
one idea can pile up as it can in what it keeps.
"""

import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

from hearth.remembering.fixation import content_words
from hearth.remembering.knowledge import craft_key, name_word
from hearth.resident.evidence import borne_out_by
from hearth.storage import db_time, parse_db_time, transaction
from hearth.words import one_line

# On its mind on ON_MIND_DAYS different days within ON_MIND_WITHIN, a subject may get
# a view; at most VIEWS_A_NIGHT are formed or changed a night, and at most
# SUBJECTS_SHOWN subjects are shown, each with at most SAID_SHOWN of what it said.
ON_MIND_DAYS = 2
ON_MIND_WITHIN = timedelta(days=7)
VIEWS_A_NIGHT = 3
SUBJECTS_SHOWN = 6
SAID_SHOWN = 3

# How firm a view is, from 0 to 1: see above.
FIRST_FIRMNESS = 0.3
HOLDS_UP_SHARE = 0.25
CHANGED_SHARE = 0.5
UNTHOUGHT_AFTER = timedelta(days=7)
WEAKENS_BY = 0.1
LAPSES_UNDER = 0.15
LAPSES_AFTER = timedelta(days=28)

# How firm a view is, in words, from the firmest: anything less is only starting.
FIRMLY = ((0.7, "you are sure of it"), (0.4, "you think so"))
STARTING = "you are starting to think so"

# A view is at most MAX_VIEW_CHARS long, why it changed at most MAX_WHY_CHARS, and a
# sentence it said at most MAX_SAID_CHARS (longer ones are cut).
MAX_VIEW_CHARS = 200
MAX_WHY_CHARS = 160
MAX_SAID_CHARS = 300

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

type Kind = Literal["place", "craft", "interest"]
type Ending = Literal["changed", "lapsed"]


def interest_key(interest_id: int) -> str:
    return f"interest:{interest_id}"


@dataclass(frozen=True, slots=True)
class Subject:
    """Something a view can be about. `key` is internal and never shown (the same
    key as in what it knows, for places and crafts); `name` is how it is named ("the
    path by the stream"). `activities` are the labels of what can be done at a
    place."""

    key: str
    kind: Kind
    name: str
    activities: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class View:
    """What it thinks of a subject. `id` is internal and never shown. `firmness` is
    as of `held_on`, the last day its subject was on its mind."""

    id: int
    subject: str
    name: str
    text: str
    evidence: str
    firmness: float
    formed_at: datetime
    held_on: date

    def firmness_on(self, day: date) -> float:
        """How firm it is on `day`: weaker for each day past UNTHOUGHT_AFTER that
        its subject has not been on its mind."""
        past = (day - self.held_on).days - UNTHOUGHT_AFTER.days
        return self.firmness * (1 - WEAKENS_BY) ** max(0, past)

    def firmly(self, day: date) -> str:
        """How firm it is on `day`, in words: "you think so"."""
        firmness = self.firmness_on(day)
        return next((words for at, words in FIRMLY if firmness >= at), STARTING)


@dataclass(frozen=True, slots=True)
class FormerView:
    """What it used to think: changed (with `why`) or lapsed, on `ended_at`."""

    name: str
    text: str
    ended: Ending
    ended_at: datetime
    why: str | None


@dataclass(frozen=True, slots=True)
class ProposedView:
    """A view reflection gives about a subject, by its key, checked when it is taken
    in. `why` is needed to change its mind."""

    subject: str
    text: str
    evidence: str
    why: str = ""


@dataclass(frozen=True, slots=True)
class ViewChanges:
    """`changed` pairs each view given up with the one that replaced it."""

    formed: list[View] = field(default_factory=list)
    changed: list[tuple[View, View]] = field(default_factory=list)


def on_its_mind(
    subjects: Sequence[Subject],
    texts: Sequence[str],
    notes: Sequence[tuple[str, str]] = (),
) -> dict[str, str]:
    """The subjects its own words name, each with the first sentence that names it:
    from `texts` (its diary, replies and pins), and a craft also from `notes`, the
    (craft, text) of what it noted after practicing."""
    sentences = [sentence for text in texts for sentence in _sentences(text)]
    worded = [(sentence, content_words(sentence)) for sentence in sentences]
    said: dict[str, str] = {}
    for subject in subjects:
        word = name_word(subject.name)
        if word is None:
            continue
        found = next((s for s, words in worded if word in words), None)
        if found is not None:
            said[subject.key] = found
    for craft, text in notes:
        first = next(iter(_sentences(text)), None)
        if first is not None:
            said.setdefault(craft_key(craft), first)
    return said


class Views:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def note_on_mind(self, day: date, said: Mapping[str, str]) -> None:
        """Note what was on its mind on `day`, with what it said about each."""
        with transaction(self.conn):
            self.conn.executemany(
                "INSERT OR IGNORE INTO on_mind (subject, day, said) VALUES (?, ?, ?)",
                [(key, day.isoformat(), text) for key, text in said.items()],
            )

    def on_mind_on(self, day: date) -> set[str]:
        """The subjects on its mind on `day`, by key."""
        rows = self.conn.execute(
            "SELECT subject FROM on_mind WHERE day = ?", (day.isoformat(),)
        ).fetchall()
        return {row[0] for row in rows}

    def lately(self, day: date) -> dict[str, list[tuple[date, str]]]:
        """For each subject on its mind on `day`, what it said about it on each day
        within ON_MIND_WITHIN, the latest first."""
        rows = self.conn.execute(
            """
            SELECT subject, day, said FROM on_mind WHERE day > ? AND day <= ?
            ORDER BY day DESC
            """,
            ((day - ON_MIND_WITHIN).isoformat(), day.isoformat()),
        ).fetchall()
        lately: dict[str, list[tuple[date, str]]] = {}
        for row in rows:
            said = (date.fromisoformat(row["day"]), row["said"])
            lately.setdefault(row["subject"], []).append(said)
        return {key: said for key, said in lately.items() if said[0][0] == day}

    def current(self) -> list[View]:
        """What it thinks now, the earliest formed first."""
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM views WHERE ended IS NULL ORDER BY formed_at, id"
        ).fetchall()
        return [_view(row) for row in rows]

    def former(self, limit: int) -> list[FormerView]:
        """The latest `limit` views it gave up or let lapse, the latest first."""
        rows = self.conn.execute(
            """
            SELECT name, text, ended, ended_at, why FROM views WHERE ended IS NOT NULL
            ORDER BY ended_at DESC, id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            FormerView(
                row["name"],
                row["text"],
                row["ended"],
                parse_db_time(row["ended_at"]),
                row["why"],
            )
            for row in rows
        ]

    def revise(
        self,
        proposed: Sequence[ProposedView],
        said: Mapping[str, Sequence[str]],
        names: Mapping[str, str],
        day: date,
        at: datetime,
    ) -> ViewChanges:
        """Take in a night's views, up to VIEWS_A_NIGHT of them: about subjects that
        were shown (`said` holds what it said about each, which evidence must quote,
        and `names` how each is named), in plain words of a sensible length. A view
        of a subject it already thinks something of changes its mind, which needs a
        why. All at once: a failure partway takes in none of them."""
        changes = ViewChanges()
        with transaction(self.conn):
            held = {view.subject: view for view in self.current()}
            for item in proposed:
                if len(changes.formed) + len(changes.changed) >= VIEWS_A_NIGHT:
                    break
                text = one_line(item.text)
                evidence = one_line(item.evidence)
                why = one_line(item.why)
                if (
                    item.subject not in said
                    or item.subject not in names
                    or not 0 < len(text) <= MAX_VIEW_CHARS
                    or not borne_out_by(evidence, said[item.subject])
                ):
                    continue
                before = held.get(item.subject)
                if before is None:
                    view = self._add(
                        item.subject,
                        names[item.subject],
                        text,
                        evidence,
                        FIRST_FIRMNESS,
                        day,
                        at,
                    )
                    changes.formed.append(view)
                else:
                    if (
                        not 0 < len(why) <= MAX_WHY_CHARS
                        or text.casefold() == before.text.casefold()
                    ):
                        continue
                    # Never below the lapse line, or it would lapse the night it
                    # formed.
                    firmness = max(
                        before.firmness_on(day) * CHANGED_SHARE, LAPSES_UNDER
                    )
                    self._end(before, "changed", at, why)
                    view = self._add(
                        item.subject, before.name, text, evidence, firmness, day, at
                    )
                    changes.changed.append((before, view))
                held[item.subject] = view
        return changes

    def hold(self, day: date) -> list[View]:
        """Each view whose subject was on its mind on `day`, and that it did not form
        or change that day, holds up and grows firmer, all at once. Returns them."""
        on_mind = self.on_mind_on(day)
        held = []
        with transaction(self.conn):
            for view in self.current():
                if view.subject not in on_mind or view.held_on >= day:
                    continue
                firmness = view.firmness_on(day)
                firmness += (1 - firmness) * HOLDS_UP_SHARE
                self.conn.execute(
                    "UPDATE views SET firmness = ?, held_on = ? WHERE id = ?",
                    (firmness, day.isoformat(), view.id),
                )
                held.append(view)
        return held

    def fade(self, day: date, at: datetime) -> list[View]:
        """Let lapse the views too weak by `day`, or unthought for LAPSES_AFTER, all
        at once. Returns them."""
        lapsed = [
            view
            for view in self.current()
            if view.firmness_on(day) < LAPSES_UNDER
            or day - view.held_on >= LAPSES_AFTER
        ]
        with transaction(self.conn):
            for view in lapsed:
                self._end(view, "lapsed", at)
        return lapsed

    def _add(
        self,
        subject: str,
        name: str,
        text: str,
        evidence: str,
        firmness: float,
        day: date,
        at: datetime,
    ) -> View:
        with transaction(self.conn):
            [(view_id,)] = self.conn.execute(
                """
                INSERT INTO views
                    (subject, name, text, evidence, firmness, formed_at, held_on)
                VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id
                """,
                (subject, name, text, evidence, firmness, db_time(at), day.isoformat()),
            ).fetchall()
        return View(view_id, subject, name, text, evidence, firmness, at, day)

    def _end(
        self, view: View, ended: Ending, at: datetime, why: str | None = None
    ) -> None:
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE views SET ended = ?, ended_at = ?, why = ? WHERE id = ?",
                (ended, db_time(at), why, view.id),
            )


_COLUMNS = "id, subject, name, text, evidence, firmness, formed_at, held_on"


def _view(row: sqlite3.Row) -> View:
    return View(
        id=row["id"],
        subject=row["subject"],
        name=row["name"],
        text=row["text"],
        evidence=row["evidence"],
        firmness=row["firmness"],
        formed_at=parse_db_time(row["formed_at"]),
        held_on=date.fromisoformat(row["held_on"]),
    )


def _sentences(text: str) -> list[str]:
    """A text's sentences, each on one line and cut to MAX_SAID_CHARS."""
    sentences = (one_line(part) for part in _SENTENCE_END.split(text))
    return [sentence[:MAX_SAID_CHARS] for sentence in sentences if sentence]
