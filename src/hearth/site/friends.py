"""The Friends page, the owner's alone: everyone with an invite to write to the
resident, with a search by name, and a way to revoke an invite, for good.

Revoking asks once more, on the same page, since it cannot be undone. Its form is
protected as the note page's are (see web). A revoked friend is listed apart, with
when it was, and keeps their name.
"""

from datetime import datetime

from hearth import storage
from hearth.mail.letters import Letters, Tally
from hearth.mail.people import People, Person, fold
from hearth.site.pages import PageContext, connect_read_only, esc, in_layout
from hearth.site.when import real_time_html
from hearth.site.words import Words
from hearth.town.clock import Clock, real_time

PATH = "/friends"


def render_friends_page(
    context: PageContext, search: str = "", revoking: str = "", revoked: str = ""
) -> str:
    """The Friends page: everyone whose name has `search` in it (everyone, without
    it); with the question whether to revoke the invite of the friend whose id is
    `revoking`, if their invite is not revoked yet; and word that the invite of the
    friend whose id is `revoked` just was."""
    conn = connect_read_only(context.database)
    try:
        people = People(conn)
        found = people.search(search)
        tallies = Letters(conn).tallies()
        asking = people.get(revoking) if revoking else None
        done = people.get(revoked) if revoked else None
    finally:
        conn.close()
    words, clock = context.words, context.clock
    # Words with no letters or digits in them search for nothing, and find everyone.
    searching = bool(fold(search))
    current = [person for person in found if person.revoked_at is None]
    gone = [person for person in found if person.revoked_at is not None]
    if current:
        items = "\n".join(
            _friend(words, clock, person, tallies.get(person.id)) for person in current
        )
    else:
        empty = "friends.no_match" if searching else "friends.no_friends"
        items = f"<li>{esc(words.say(empty))}</li>"
    said = ""
    if done is not None and done.revoked_at is not None:
        said = esc(words.say("friends.revoked", friend=done.username))
    showing = ""
    if searching:
        showing = (
            f'<p class="status">{esc(words.say("friends.showing", words=search))} '
            f'<a href="{PATH}">{esc(words.say("friends.everyone"))}</a></p>'
        )
    content = context.templates["friends"].substitute(
        confirm=(
            _confirm(context, asking)
            if asking is not None and asking.revoked_at is None
            else ""
        ),
        h_friends=esc(words.say("friends.title")),
        about=esc(words.say("friends.about", name=context.names.name)),
        done=f'<p class="sent">{said}</p>' if said else "",
        search=esc(search),
        search_label=esc(words.say("friends.search_label")),
        search_button=esc(words.say("friends.search")),
        showing=showing,
        current=items,
        revoked=_revoked(words, clock, gone, tallies),
    )
    # The Friends page never reloads itself, so nothing interrupts a search.
    return in_layout(context, PATH, content, refresh=None)


def revoke_invite(context: PageContext, person_id: str) -> Person | None:
    """Revoke a friend's invite, for good, and return them; None if there is no one
    with that id."""
    conn = storage.connect(context.database)
    try:
        return People(conn).revoke(person_id, context.clock.now())
    finally:
        conn.close()


def _friend(words: Words, clock: Clock, person: Person, tally: Tally | None) -> str:
    """A friend with an invite, and the way to revoke it."""
    link = f"{PATH}?revoke={esc(person.id)}"
    return (
        f"<li><strong>{esc(person.username)}</strong> "
        f'<a href="{link}">{esc(words.say("friends.revoke"))}</a>'
        f'<p class="status">{_about(words, clock, person, tally)}</p></li>'
    )


def _revoked(
    words: Words, clock: Clock, gone: list[Person], tallies: dict[str, Tally]
) -> str:
    """The friends whose invites are revoked, in a section of their own, if any."""
    if not gone:
        return ""
    items = "\n".join(
        f"<li><strong>{esc(person.username)}</strong>"
        f'<p class="status">{_about(words, clock, person, tallies.get(person.id))}'
        "</p></li>"
        for person in gone
    )
    title = esc(words.say("friends.revoked_title"))
    return (
        f'<section class="revoked">\n<h2>{title}</h2>\n<ul>\n{items}\n</ul>\n</section>'
    )


def _about(words: Words, clock: Clock, person: Person, tally: Tally | None) -> str:
    """When a friend came, how many notes they have written and the latest, and
    when their invite was revoked, if it was: real times, as HTML."""
    parts = [words.html("friends.came", when=_when(words, clock, person.came_at))]
    if tally is None:
        parts.append(esc(words.say("friends.no_notes")))
    else:
        parts.append(
            words.html(
                "friends.notes",
                count=tally.notes,
                when=_when(words, clock, tally.latest_at),
            )
        )
    if person.revoked_at is not None:
        parts.append(
            words.html(
                "friends.revoked_when", when=_when(words, clock, person.revoked_at)
            )
        )
    return esc(words.say("friends.separator")).join(parts)


def _confirm(context: PageContext, person: Person) -> str:
    """The question whether to revoke a friend's invite, with a form to do it and a
    way to keep it."""
    words, friend = context.words, person.username
    title = esc(words.say("friends.confirm_title", friend=friend))
    text = esc(
        words.say("friends.confirm_text", friend=friend, name=context.names.name)
    )
    return (
        '<section class="confirm">\n'
        f"<h2>{title}</h2>\n"
        f"<p>{text}</p>\n"
        f'<form method="post" action="{PATH}">\n'
        f'<input type="hidden" name="token" value="{esc(context.token)}">\n'
        f'<input type="hidden" name="person" value="{esc(person.id)}">\n'
        '<div class="answer">'
        f'<button type="submit">{esc(words.say("friends.confirm"))}</button> '
        f'<a href="{PATH}">{esc(words.say("friends.keep"))}</a></div>\n'
        "</form>\n"
        "</section>"
    )


def _when(words: Words, clock: Clock, at: datetime) -> str:
    """A town moment as the real moment it was, as a <time>: the owner lives in real
    time."""
    return real_time_html(words, real_time(clock, at))
