"""The Friends page, the owner's alone (hearth leaves it out of the public view):
everyone with an invite to write to the resident, each with how well it knows them
(see friendship), with a search by name, and a way to revoke an invite, for good.
Friends' notes never wait here: one is checked before anyone sees it, the owner too,
and one that does not pass is discarded (see screening).

Revoking asks once more, on the same page, since it cannot be undone, and takes down
everything to and from the friend (see hiding). The page asks with the token its
data carries, as the note page does (see web for how the requests are checked). A
revoked friend is listed apart, with when it was, and keeps their name.

At the front door, the page also invites someone new, and asks a new link for a
friend who lost theirs (see invite and new_link): the front door makes the links,
which only it checks, so they are not asked for at home. And it pairs the device
the owner is on there, as hearth takes the owner's forms at the front door only
from a device paired (see frontdoor.devices).
"""

import sqlite3
from collections.abc import Mapping
from datetime import datetime
from http import HTTPStatus
from urllib.parse import urlencode

from hearth import storage
from hearth.frontdoor.devices import Devices
from hearth.mail.friendship import Friendship, Friendships
from hearth.mail.hiding import take_down
from hearth.mail.letters import Letters, Tally
from hearth.mail.people import (
    MAX_USERNAME_CHARS,
    MIN_USERNAME_CHARS,
    People,
    Person,
    PersonError,
)
from hearth.site.api.shared import (
    Data,
    Refused,
    friendship_said,
    listed,
    page,
    real_moment_of,
    refusal,
)
from hearth.site.context import PageContext
from hearth.site.paths import FRIENDS
from hearth.site.translated import Translated
from hearth.site.words import Words, join_parts
from hearth.town.clock import Clock
from hearth.words import fold


def friends(context: PageContext, search: str = "", revoking: str = "") -> Data:
    """The Friends page's data: everyone whose name has `search` in it (everyone,
    without it); and the question whether to revoke the invite of the friend whose
    id is `revoking`, if their invite is not revoked yet."""

    def make(
        context: PageContext, conn: sqlite3.Connection, _: Translated, __: datetime
    ) -> Data:
        return _friends(context, conn, search, revoking)

    return page(context, make)


def _friends(
    context: PageContext, conn: sqlite3.Connection, search: str, revoking: str
) -> Data:
    people = People(conn)
    found = people.search(search)
    letters = Letters(conn)
    tallies = letters.tallies()
    friendships = Friendships(conn, context.clock).everyone()
    asking = people.get(revoking) if revoking else None
    words, clock = context.words, context.clock
    # Words with no letters or digits in them search for nothing, and find everyone.
    searching = bool(fold(search))
    # The search the page's links to revoke an invite keep, so it stays as it was
    # once the question is answered, or the invite kept.
    kept = search if searching else ""
    current = [person for person in found if person.revoked_at is None]
    gone = [person for person in found if person.revoked_at is not None]
    showing = None
    if searching:
        showing = [
            words.say("friends.showing", words=search) + " ",
            {"link": {"href": FRIENDS, "text": words.say("friends.everyone")}},
        ]
    return {
        # What the page's forms are sent with (see web).
        "token": context.token,
        # Whether they are signed on the device: at the front door (see
        # frontdoor.devices).
        "signs": context.door,
        # What a form says when hearth cannot be reached to send it.
        "trouble": words.say("errors.try_again"),
        "confirm": (
            _confirm(context, asking)
            if asking is not None and asking.revoked_at is None
            else None
        ),
        "friends": {
            **listed(
                words.say("friends.title"),
                [
                    _friend(
                        context,
                        person,
                        tallies.get(person.id),
                        friendships.get(person.id),
                        kept,
                    )
                    for person in current
                ],
                words.say("friends.no_match" if searching else "friends.no_friends"),
            ),
            "about": words.say("friends.about", name=context.names.name),
            "search": {
                "label": words.say("friends.search_label"),
                "button": words.say("friends.search"),
            },
            "showing": showing,
        },
        "revoked": _revoked(words, clock, gone, tallies),
        # Invites, and new links for friends: made at the front door alone.
        "invite": _invite(context) if context.door else None,
        # Pairing the device the owner is on: at the front door alone.
        "device": _device(words, conn) if context.door else None,
    }


def _invite(context: PageContext) -> Data:
    """What the page needs to make an invite at the front door, and a new link for a
    friend, and to show the link once it is made."""
    words = context.words
    return {
        "heading": words.say("friends.invite_title"),
        "about": words.say("friends.invite_about", name=context.names.name),
        "label": words.say("friends.invite_label"),
        "button": words.say("friends.invite_button"),
        "newLink": words.say("friends.new_link"),
        "newLinkOut": words.say("friends.new_link_out"),
        "copy": words.say("friends.copy"),
        "copied": words.say("friends.copied"),
    }


def _device(words: Words, conn: sqlite3.Connection) -> Data:
    """What the page needs to pair the device the owner is on at the front door, and
    to say whether it is (see frontdoor.devices): which only the device knows, by
    its id, so each paired device's id goes with what is said of it."""
    return {
        "heading": words.say("friends.device_title"),
        "about": words.say("friends.device_about"),
        "paired": {
            str(device.id): words.say("friends.device_paired", name=device.name)
            for device in Devices(conn).paired()
        },
        "unpaired": words.say("friends.device_unpaired"),
        "label": words.say("friends.device_label"),
        "button": words.say("friends.device_button"),
        "cannot": words.say("friends.device_cannot"),
    }


def _friend(
    context: PageContext,
    person: Person,
    tally: Tally | None,
    friendship: Friendship | None,
    search: str,
) -> Data:
    """A friend with an invite, how well the resident knows them (see
    friendship_said), and the way to revoke it (keeping the `search`)."""
    words = context.words
    return {
        "id": person.id,
        "name": person.username,
        "about": _about(words, context.clock, person, tally),
        "friendship": friendship_said(
            words, context.names.name, friendship, person.username
        ),
        "revoke": {
            "href": _revoking(person, search),
            "text": words.say("friends.revoke"),
        },
    }


def _revoked(
    words: Words, clock: Clock, gone: list[Person], tallies: Mapping[str, Tally]
) -> Data | None:
    """The friends whose invites are revoked, in a section of their own, if any."""
    if not gone:
        return None
    return {
        "heading": words.say("friends.revoked_title"),
        "items": [
            {
                "id": person.id,
                "name": person.username,
                "about": _about(words, clock, person, tallies.get(person.id)),
            }
            for person in gone
        ],
    }


def _about(
    words: Words, clock: Clock, person: Person, tally: Tally | None
) -> list[object]:
    """When a friend came, how many notes they have written and the latest, and
    when their invite was revoked, if it was: real times, in a sentence in parts."""
    said = [
        words.parts(
            "friends.came", when={"time": real_moment_of(words, clock, person.came_at)}
        )
    ]
    if tally is None:
        said.append([words.say("friends.no_notes")])
    else:
        when = {"time": real_moment_of(words, clock, tally.latest_at)}
        said.append(words.parts("friends.notes", count=tally.notes, when=when))
    if person.revoked_at is not None:
        when = {"time": real_moment_of(words, clock, person.revoked_at)}
        said.append(words.parts("friends.revoked_when", when=when))
    return _joined(words.say("friends.separator"), said)


def _joined(separator: str, sentences: list[list[object]]) -> list[object]:
    """Sentences in parts, one after another with `separator` between them, its text
    joining the text around it, as in a sentence (see Words.parts)."""
    pieces: list[object] = []
    for number, sentence in enumerate(sentences):
        pieces += ([separator] if number else []) + sentence
    return join_parts(pieces)


def _confirm(context: PageContext, person: Person) -> Data:
    """The question whether to revoke a friend's invite, with a way to do it and a
    way to keep it."""
    words, friend = context.words, person.username
    return {
        "person": person.id,
        "heading": words.say("friends.confirm_title", friend=friend),
        "text": words.say(
            "friends.confirm_text", friend=friend, name=context.names.name
        ),
        "confirm": words.say("friends.confirm"),
        "keep": words.say("friends.keep"),
    }


def _revoking(person: Person, search: str = "") -> str:
    """The page's address asking whether to revoke a friend's invite, keeping the
    `search` it was asked from, if any."""
    asked = {"q": search, "revoke": person.id} if search else {"revoke": person.id}
    return f"{FRIENDS}?{urlencode(asked)}"


# --- What its forms do --------------------------------------------------------------


def revoke(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Revoke a friend's invite (`person`, their id), for good, take down everything
    to and from them (see hiding), all at once, through `conn`, and say so; raises
    Refused if there is no one with that id."""
    person_id = fields.get("person", "")
    person = None
    if person_id:
        now = context.clock.now()
        with storage.transaction(conn):
            person = People(conn).revoke(person_id, now)
            if person is not None:
                take_down(conn, person.id, now)
    if person is None:
        raise refusal(context.words, HTTPStatus.NOT_FOUND, "no_friend")
    return {"said": context.words.say("friends.revoked", friend=person.username)}


def invite(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Invite someone new by the username they are to have (`username`), checked as
    every username is (see clean_username), the resident's names and the owner's in
    any language taken (see Identity.names_taken), and keep them, through `conn`; and
    say so, with who they are, for the front door to make their link (see
    frontdoor.queue). Raises Refused, saying why, for a username that cannot be."""
    people = People(conn, taken=context.resident.names_taken())
    try:
        person = people.add(fields.get("username", ""), context.clock.now())
    except PersonError as error:
        raise _no_username(context.words, error) from error
    said = context.words.say("friends.invite_made", friend=person.username)
    return {"said": said, "person": person.id, "name": person.username}


def new_link(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Say that a friend who lost their link (`person`, their id), whose invite is
    not revoked, is to have a new one, with who they are, for the front door to make
    it, stopping the one before (see frontdoor.queue); and, if `devices` is
    "log_out" (a link that may have got into other hands), logging out every device
    the ones before logged in, which the answer's `devices` tells the front door.
    Raises Refused if there is no such friend."""
    person = People(conn).friend(fields.get("person", ""))
    if person is None:
        raise refusal(context.words, HTTPStatus.NOT_FOUND, "no_friend")
    made = {"person": person.id, "name": person.username}
    if fields.get("devices") == "log_out":
        said = context.words.say("friends.new_link_out_made", friend=person.username)
        return {"said": said, **made, "devices": "logged_out"}
    said = context.words.say("friends.new_link_made", friend=person.username)
    return {"said": said, **made}


def _no_username(words: Words, error: PersonError) -> Refused:
    """Why a username cannot be one, as the page says it."""
    status = HTTPStatus.CONFLICT if error.reason == "taken" else HTTPStatus.BAD_REQUEST
    return refusal(
        words,
        status,
        f"username.{error.reason}",
        least=MIN_USERNAME_CHARS,
        most=MAX_USERNAME_CHARS,
    )
