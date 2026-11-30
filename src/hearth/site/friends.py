"""The Friends page, the owner's alone: the friends' notes held for the owner, and
everyone with an invite to write to the resident, with a search by name, and a way
to revoke an invite, for good.

A held note (see screening), or one not checked yet, comes first, with who wrote it,
when, what it says and why it was held, and the owner lets it through to the
resident or throws it away, for good. Revoking asks once more, on the same page,
since it cannot be undone, and takes down everything to and from the friend (see
hiding). The forms are protected as the note page's are (see web). A revoked friend
is listed apart, with when it was, and keeps their name.
"""

from datetime import datetime

from hearth import storage
from hearth.mail.hiding import take_down
from hearth.mail.letters import Letter, Letters, Tally
from hearth.mail.people import People, Person, fold, name_of
from hearth.site.pages import PageContext, connect_read_only, esc, in_layout
from hearth.site.when import real_time_html
from hearth.site.words import Words
from hearth.town.clock import Clock, real_time

PATH = "/friends"
# What the owner can do with a note held for them.
DECISIONS = ("let_through", "throw_away")


def render_friends_page(
    context: PageContext,
    search: str = "",
    revoking: str = "",
    revoked: str = "",
    decided: str = "",
) -> str:
    """The Friends page: the notes held for the owner; everyone whose name has
    `search` in it (everyone, without it); with the question whether to revoke the
    invite of the friend whose id is `revoking`, if their invite is not revoked
    yet; and word that the invite of the friend whose id is `revoked` just was, or
    that a held note was just let through or thrown away (`decided`, one of
    DECISIONS)."""
    conn = connect_read_only(context.database)
    try:
        people = People(conn)
        found = people.search(search)
        letters = Letters(conn)
        tallies = letters.tallies()
        held = letters.held()
        known = people.known(context.names.keeper)
        everyone = {person.id: person for person in people.everyone()}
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
    elif decided in DECISIONS:
        said = esc(words.say(f"friends.{decided}_done", name=context.names.name))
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
        held=_held(context, held, known, everyone),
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
    """Revoke a friend's invite, for good, and take down everything to and from
    them (see hiding); return them, or None if there is no one with that id."""
    conn = storage.connect(context.database)
    try:
        now = context.clock.now()
        person = People(conn).revoke(person_id, now)
        if person is not None:
            take_down(conn, person.id, now)
        return person
    finally:
        conn.close()


def decide_note(context: PageContext, letter_id: str, decision: str) -> Letter | None:
    """Let a note held for the owner through to the resident, or throw it away, for
    good (`decision`, one of DECISIONS), and return it; None if no such note is
    waiting for the owner."""
    if decision not in DECISIONS or not letter_id.isdecimal():
        return None
    conn = storage.connect(context.database)
    try:
        letters = Letters(conn)
        if decision == "let_through":
            return letters.let_through(int(letter_id), context.clock.now())
        return letters.throw_away(int(letter_id), context.clock.now())
    finally:
        conn.close()


def _held(
    context: PageContext,
    held: list[Letter],
    known: dict[str, str],
    everyone: dict[str, Person],
) -> str:
    """The notes waiting for the owner, in a section of their own, if any: held, or
    not checked yet, oldest first, each with a form to let it through or throw it
    away, and a way to revoke the invite of who wrote it, if it is not revoked
    yet."""
    if not held:
        return ""
    words = context.words
    items = "\n".join(
        _held_note(context, letter, name_of(letter.person, known), everyone)
        for letter in held
    )
    title = esc(words.say("friends.held_title"))
    about = esc(words.say("friends.held_about", name=context.names.name))
    return (
        f'<section class="held">\n<h2>{title}</h2>\n'
        f'<p class="status">{about}</p>\n<ul>\n{items}\n</ul>\n</section>'
    )


def _held_note(
    context: PageContext, letter: Letter, name: str, everyone: dict[str, Person]
) -> str:
    """A note waiting for the owner: who wrote it, when, why it was held (or that
    it is not checked yet), and what it says, with its form."""
    words = context.words
    if letter.screening == "held":
        how = esc(words.say("friends.held_why", why=letter.screened_why or ""))
    else:
        how = esc(words.say("friends.not_checked"))
    when = _when(words, context.clock, letter.at)
    separator = esc(words.say("friends.separator"))
    person = everyone.get(letter.person)
    revoke = ""
    if person is not None and person.revoked_at is None:
        their = esc(words.say("friends.revoke_their", friend=name))
        revoke = f'\n<p><a href="{PATH}?revoke={esc(person.id)}">{their}</a></p>'
    buttons = " ".join(
        f'<button type="submit" name="action" value="{decision}">'
        f"{esc(words.say(f'friends.{decision}'))}</button>"
        for decision in DECISIONS
    )
    return (
        f"<li><strong>{esc(name)}</strong> "
        f'<span class="status">{when}{separator}{how}</span>\n'
        f'<p class="entry">{esc(letter.text)}</p>\n'
        f'<form method="post" action="{PATH}" class="answer">\n'
        f'<input type="hidden" name="token" value="{esc(context.token)}">\n'
        f'<input type="hidden" name="letter" value="{letter.id}">\n'
        f"{buttons}\n</form>{revoke}</li>"
    )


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
        '<input type="hidden" name="action" value="revoke">\n'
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
