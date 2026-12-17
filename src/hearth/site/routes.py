"""What the app may ask hearth for, by path: its pages' data, its actions, and
which of them each view of the front door has."""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from hearth.site.api.about import about
from hearth.site.api.days import days
from hearth.site.api.details import details
from hearth.site.api.frame import frame, me
from hearth.site.api.friends import friends, invite, new_link, revoke
from hearth.site.api.hollow import leave_gift
from hearth.site.api.letters import letters
from hearth.site.api.memories import memories
from hearth.site.api.note import answer_craft, hide, leave_note, note
from hearth.site.api.shared.page import Action
from hearth.site.api.town import cards, panels
from hearth.site.api.town_state import town_state
from hearth.site.api.who_it_is import who_it_is
from hearth.site.api.writing import writing
from hearth.site.context import PageContext
from hearth.site.paths import FRIENDS, NOTE

# The owner's own data, which they alone may ask for, with a search or a question.
OWNERS_DATA = ("/api/note", "/api/friends")
# The owner's own pages and their data, never served in the public view.
OWNERS_PAGES = frozenset({NOTE, FRIENDS, *OWNERS_DATA})

# The data the app asks for, by path.
APP_DATA: Mapping[str, Callable[[PageContext, Mapping[str, list[str]]], object]] = {
    "/api/frame": lambda context, _: frame(context),
    # Who is logged in; at the front door, the door says.
    "/api/me": lambda context, _: me(context),
    "/api/details": lambda context, _: details(context),
    "/api/self": lambda context, _: who_it_is(context),
    # Today's thoughts, when the page has them open.
    "/api/days": lambda context, query: days(
        context, thoughts=query.get("thoughts") == ["1"]
    ),
    "/api/memories": lambda context, _: memories(context),
    # The Town page: its panels, the town's state, and its cards.
    "/api/town": lambda context, _: panels(context),
    "/api/town/state": lambda context, _: town_state(context),
    "/api/town/cards": lambda context, _: cards(context),
    # A piece of its writing, whole, by its number, when it is opened.
    "/api/writing": lambda context, query: writing(context, query.get("work", [""])[0]),
    # The note page, with any question it asks and the month it has open.
    "/api/note": lambda context, query: note(
        context, hiding=query.get("hide", [""])[0], month=query.get("month", [""])[0]
    ),
    # The Friends page, with its search and any question it asks.
    "/api/friends": lambda context, query: friends(
        context,
        search=query.get("q", [""])[0],
        revoking=query.get("revoke", [""])[0],
    ),
    # Letters, with the month it has open.
    "/api/letters": lambda context, query: letters(
        context, month=query.get("month", [""])[0]
    ),
    "/api/about": lambda context, _: about(context),
}


def _made_at(asked: str) -> Callable[[PageContext], object]:
    """How the app's data asked for at `asked`, a path with its query, if any, is
    made, for data made before it is asked for."""
    url = urlsplit(asked)
    make, query = APP_DATA[url.path], parse_qs(url.query)
    return lambda context: make(context, query)


# What the front door is sent of each view: the public's; the owner's, but for a
# search or a question (asked through the queue); and what is a friend's alone.
PUBLIC_DATA: Mapping[str, Callable[[PageContext], object]] = {
    asked: _made_at(asked)
    for asked in (
        "/api/frame",
        "/api/details",
        "/api/self",
        "/api/days",
        "/api/days?thoughts=1",
        "/api/memories",
        "/api/town",
        "/api/town/state",
        "/api/town/cards",
        "/api/letters",
        "/api/about",
    )
}
OWNER_DATA: Mapping[str, Callable[[PageContext], object]] = {
    **PUBLIC_DATA,
    **{asked: _made_at(asked) for asked in OWNERS_DATA},
}
FRIEND_DATA: Mapping[str, Callable[[PageContext], object]] = {
    asked: PUBLIC_DATA[asked]
    for asked in ("/api/town", "/api/town/cards", "/api/letters")
}


@dataclass(frozen=True)
class AskedData:
    """Data asked for with something open: the page a view must have for it, the
    question it is asked with, and what may answer it."""

    page: str
    question: str
    answers: re.Pattern[str]


MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
WORK_NUMBER = re.compile(r"[1-9][0-9]{0,9}")
# By path ("/api/letters?month=2026-11", "/api/writing?work=12"). The front door
# is sent it only while someone looks at it (its ASKED_DATA match these).
ASKED_DATA: Mapping[str, AskedData] = {
    "/api/letters": AskedData("/api/letters", "month", MONTH),
    "/api/note": AskedData("/api/note", "month", MONTH),
    "/api/writing": AskedData("/api/town/cards", "work", WORK_NUMBER),
}


def asked_data(
    asked: str, data: Mapping[str, Callable[[PageContext], object]]
) -> Callable[[PageContext], object] | None:
    """How the data `asked` is made, if it is one of ASKED_DATA's and `data` (a
    view's) has its page; else None."""
    path, _, query = asked.partition("?")
    question, _, answer = query.partition("=")
    found = ASKED_DATA.get(path)
    if (
        found is None
        or found.page not in data
        or question != found.question
        or found.answers.fullmatch(answer) is None
    ):
        return None
    return _made_at(asked)


# What the app asks hearth to do, by path, each with what it is for the log.
APP_ACTIONS: Mapping[str, tuple[Action, str]] = {
    "/api/note": (leave_note, "save the note"),
    "/api/craft": (answer_craft, "save the answer"),
    "/api/hide": (hide, "take the letter down"),
    "/api/revoke": (revoke, "revoke the invite"),
    "/api/gift": (leave_gift, "leave the gift"),
}
# What a friend may ask at the front door (as its FRIEND_KINDS), and what may come
# unnamed: a gift left anonymously.
FRIEND_ACTIONS = frozenset({"/api/note", "/api/gift"})
ANONYMOUS_ACTIONS = frozenset({"/api/gift"})
# What the owner asks at the front door alone, which makes links.
DOOR_ACTIONS: Mapping[str, tuple[Action, str]] = {
    "/api/invite": (invite, "make the invite"),
    "/api/link": (new_link, "make a new link"),
}
