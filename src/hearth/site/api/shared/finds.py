"""What it found and keeps, as the pages name it."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from hearth.mail.people import name_of
from hearth.site.api.shared.page import Page
from hearth.town.finds import Finds, Found
from hearth.town.mending import Mending


@dataclass(frozen=True, slots=True)
class Collected:
    """Something in its collection, and whether it went in mended."""

    found: Found
    at: datetime
    mended: bool


def collection(conn: sqlite3.Connection) -> list[Collected]:
    """What is in its collection, latest in first."""
    mended = {thing.found.id for thing in Mending(conn).mended()}
    collected = [
        Collected(found, found.decided_at or found.at, found.id in mended)
        for found in reversed(Finds(conn, ()).kept())
    ]
    # A stable sort: of those that went in at once, the latest found first.
    return sorted(collected, key=lambda thing: thing.at, reverse=True)


def found_words(
    page: Page, found: Found, mended: bool = False, table: str = "found"
) -> str:
    """Something it found, by name, with where (or, for a gift, who gave it) and
    whether it mended it, as `table`'s wording says."""
    name, where = find_name(page, found), page.context.town_words.where(found.place)
    words = page.words
    if found.gift is not None:
        if found.given_by is None:
            giver = words.say("found.anonymous")
        else:
            giver = name_of(found.given_by, page.known)
        key = f"{table}.gift_mended" if mended else f"{table}.gift"
        return words.say(key, name=name, giver=giver)
    if mended:
        if where:
            return words.say(f"{table}.mended_at", name=name, where=where)
        return words.say(f"{table}.mended", name=name)
    return words.say(f"{table}.at", name=name, where=where) if where else name


def find_name(page: Page, found: Found) -> str:
    """A find's name in the page's language."""
    if found.made_up or found.gift is not None:
        return page.said.text(found.name)
    return page.context.town_words.find(found.name)
