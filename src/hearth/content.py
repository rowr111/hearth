"""What hearth comes with, loaded once for a run: the town, and the finds, gifts,
happenings and books in it."""

from dataclasses import dataclass
from typing import Self

from hearth.reading.books import Book, load_books
from hearth.town.finds import FINDS_FILE, Find, load_finds
from hearth.town.gifts import GIFTS_FILE, Gift, load_gifts
from hearth.town.happenings import HAPPENINGS_FILE, Happening, load_happenings
from hearth.town.world import Town, load_town


@dataclass(frozen=True, slots=True)
class Content:
    """The town, and what is listed for it; a list left out is empty."""

    town: Town
    finds: tuple[Find, ...] = ()
    gifts: tuple[Gift, ...] = ()
    happenings: tuple[Happening, ...] = ()
    books: tuple[Book, ...] = ()

    @classmethod
    def load(cls) -> Self:
        """Each from its file, checked as it loads."""
        town = load_town()
        return cls(
            town,
            finds=load_finds(FINDS_FILE, town),
            gifts=load_gifts(GIFTS_FILE),
            happenings=load_happenings(HAPPENINGS_FILE, town),
            books=load_books(),
        )
