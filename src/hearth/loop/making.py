"""Where the resident makes something of its own, one go at a time: a piece at the
desk, a painting at the easel, a tune at the keyboard."""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import ClassVar

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life
from hearth.making.works import WorkKind, Works
from hearth.thinking.prompts import AtWork


class Maker(ABC):
    """Where the resident makes something of its own at its `craft`, kept in `works`,
    one go at a time; `crafting` has its notes on its crafts."""

    # Its craft, which is also the kind of work it makes.
    craft: ClassVar[WorkKind]

    def __init__(self, life: Life, crafting: Crafting, works: Works | None) -> None:
        self.life = life
        self.crafting = crafting
        self.works = works

    def _at_work(self, at: datetime, place: str, doing: str) -> AtWork:
        """What it has to go on as it sits down at its craft at `place`, `doing` as the
        sitting reads."""
        life = self.life
        today = life.feed_today(at)
        return AtWork(
            now=at,
            craft=self.craft,
            feelings=life.needs.describe(),
            doing=doing,
            today=today,
            # What it noticed today, and where it is, bring up what it knows; anyone
            # may see, hear or read what it makes, so nothing tied to a person.
            known=life.known_in_public(today, place, at),
            interests=life.described_interests(at),
            threads=life.described_threads(),
            practice_notes=self.crafting.earlier_notes(self.craft),
        )

    @abstractmethod
    def make(self, at: datetime, place: str, doing: str) -> list[str]:
        """One go at making something of its own, `doing` as the go reads ("painting
        at the easel"). Returns what it made, as the note on the go is told it."""
