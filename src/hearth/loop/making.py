"""Where the resident makes something of its own, one go at a time: a piece at the
desk, a painting at the easel, a tune at the keyboard (see Maker)."""

from abc import ABC, abstractmethod
from datetime import datetime

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life
from hearth.making.works import Work, Works


class Maker(ABC):
    """Where the resident makes something of its own, kept in `works`: one go at
    making it (make), and what it made just now, as the note on that go is told
    it (made_lines). `crafting` has its notes on its crafts."""

    def __init__(self, life: Life, crafting: Crafting, works: Works | None) -> None:
        self.life = life
        self.crafting = crafting
        self.works = works
        # What it made just now, if anything, for the note on the go at its craft
        # that follows (see the crafts' practice_go).
        self.made: Work | None = None

    @abstractmethod
    def make(self, at: datetime, place: str, doing: str) -> None:
        """One go at making something of its own, `doing` as the go reads ("painting
        at the easel")."""

    @abstractmethod
    def made_lines(self) -> list[str]:
        """What it made just now, if anything, as the note on the go is told it."""
