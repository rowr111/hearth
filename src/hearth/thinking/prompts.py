"""The prompt pieces every thinker shares; the mind's own prompt is in choosing."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from hearth.remembering.memory import FeedEntry
from hearth.remembering.nights import Night
from hearth.resident.character import Character
from hearth.resident.crafts import PracticeNote
from hearth.resident.identity import Identity
from hearth.town.clock import day_number, day_of, day_text, to_local, town_moment
from hearth.words import join, listed

# How many of the newest lines of today's feed it is shown.
FEED_LINES = 60


def introduction(identity: Identity, lines: Sequence[str] = ()) -> str:
    """Who it is, opening every prompt; `lines` are the owner's, then its own."""
    held = "\n".join(listed("This is who you are:", lines))
    character = f"\n\n{held}" if held else ""
    return (
        f"You are {identity.name}, a {identity.species} who lives in "
        f"{town_named(identity.town)}."
        f"{character}"
    )


def held_texts(character: Character | None) -> list[str]:
    """The owner's lines and its own, or none without a `character`."""
    return character.texts() if character else []


def town_named(town: str | None, kind: str = "small town") -> str:
    """The town as told: "Scrapwood, a small town", or "a small town" if unnamed."""
    return f"{town}, a {kind}" if town else f"a {kind}"


def year_ago(night: Night | None) -> str:
    """What it made of this day a year ago, as it summed it up that night; or ""."""
    if night is None or not night.summary:
        return ""
    day = day_text(day_of(night.day))
    return f"A year ago today ({day}), in brief: {night.summary}"


def bulleted(heading: str, items: Iterable[str]) -> list[str]:
    """`heading` over `items`, after a blank line; nothing without items."""
    section = listed(heading, items)
    return ["", *section] if section else []


def clocked(entry: FeedEntry) -> str:
    """A feed line with its time: "14:05 found a blue feather"."""
    return f"{to_local(entry.at):%H:%M} {entry.text}"


def today_so_far(today: Sequence[FeedEntry]) -> list[str]:
    """Its newest FEED_LINES feed lines, clocked, without what it only started."""
    done = [entry for entry in today if not entry.text.startswith("started ")]
    return [clocked(entry) for entry in done[-FEED_LINES:]]


def into_line(interests: Sequence[str]) -> str:
    return f"What you are into: {join(interests)}."


def crafts_line(practice: Mapping[str, str]) -> str:
    crafts = ", ".join(f"{skill} ({standing})" for skill, standing in practice.items())
    return f"Your crafts: {crafts}."


def days_in_brief(nights: Sequence[Night]) -> list[str]:
    """The days before as it summed each up that night, oldest first."""
    return [
        f"{day_text(day_of(night.day))}: {night.summary}"
        for night in nights
        if night.summary
    ]


def last_notes(nights: Sequence[Night]) -> Sequence[str]:
    """The notes it left itself on the latest of `nights` (oldest first), if any."""
    return nights[-1].notes if nights else ()


@dataclass(frozen=True, slots=True)
class AtWork:
    """What it has to go on as it sits down to make something at its `craft`."""

    now: datetime
    craft: str
    feelings: str
    doing: str = ""
    today: Sequence[FeedEntry] = ()
    known: Sequence[str] = ()
    interests: Sequence[str] = ()
    threads: Sequence[str] = ()
    practice_notes: Sequence[PracticeNote] = ()

    def lines(self) -> list[str]:
        """The opening of the prompt to make something."""
        parts = [f"It is {town_moment(self.now)}."]
        if self.doing:
            parts.append(f"You are {self.doing}.")
        parts += bulleted("Today so far:", today_so_far(self.today))
        parts += ["", self.feelings]
        parts += bulleted("What comes to mind:", self.known)
        if self.interests:
            parts += ["", into_line(self.interests)]
        parts += bulleted("What you are in the middle of:", self.threads)
        parts += bulleted(
            f"Your latest notes on {self.craft}:",
            (
                f"{day_text(day_number(note.at))}: {note.text}"
                for note in self.practice_notes
            ),
        )
        return parts


@dataclass(frozen=True, slots=True)
class Surroundings:
    """Where it is, for what it comes across; `place` is its key, never shown."""

    place: str
    place_name: str
    description: str
    things: tuple[str, ...]
    part: str
    time: str
    weather: str
    doing: str

    def lines(self) -> list[str]:
        """The place, what is around, the time and the weather, as told to the model."""
        parts = [f"Where it is: {self.place_name}. {self.description}"]
        if self.things:
            parts.append(f"Around it: {join(self.things)}.")
        parts.append(f"The time: {self.part}, {self.time}.")
        if self.weather:
            parts.append(f"The weather: {self.weather}")
        return parts
