"""The note page, the owner's alone (hearth leaves it out of the public view): the
resident's ask to learn a craft, if one is waiting; the form to leave it a note,
from the owner or, so friends' notes can be tried on this machine, from a friend,
and answering something on the noticeboard if the note says so; the letters
between it and everyone, newest first; and, when the page asks, the question
whether to take a letter down.

And what its forms do: leave a note in the mailbox, answer the ask, and take a
letter down (see hiding). The page asks with the token its data carries (see web
for how the requests are checked)."""

import sqlite3
from collections.abc import Mapping
from datetime import datetime, time, timedelta
from http import HTTPStatus

from hearth import storage
from hearth.mail.board import Board, Pin
from hearth.mail.hiding import hide_letter
from hearth.mail.letters import (
    FRIEND_NOTES_A_DAY,
    MAX_LETTER_CHARS,
    Letter,
    LetterError,
    Letters,
)
from hearth.mail.people import KEEPER, People, Person, name_of
from hearth.resident.crafts import Craft, Crafts
from hearth.site.api.shared import (
    Data,
    Refused,
    listed,
    page,
    real_moment,
    refusal,
    written,
)
from hearth.site.pages import PageContext
from hearth.site.translated import Translated
from hearth.site.when import real_when
from hearth.site.words import Words
from hearth.town.clock import Clock, real_clock, real_time, town_at

NOTES_SHOWN = 10

# The answers the owner can give an ask to learn a craft.
ANSWERS = {"yes": True, "no": False}


def note(context: PageContext, hiding: str = "") -> Data:
    """The note page's data. `hiding` is the id of a letter to ask whether to take
    down, if it is still shown."""

    def make(
        context: PageContext, conn: sqlite3.Connection, said: Translated, _: datetime
    ) -> Data:
        return _note_page(context, conn, said, hiding)

    return page(context, make)


def _note_page(
    context: PageContext, conn: sqlite3.Connection, said: Translated, hiding: str
) -> Data:
    words, names, clock = context.words, context.names, context.clock
    letters = Letters(conn)
    notes = letters.latest(NOTES_SHOWN)
    to_hide = letters.get(int(hiding)) if hiding.isdecimal() else None
    people = People(conn)
    known = people.known(names.keeper)
    friends = [p for p in people.everyone() if p.revoked_at is None]
    board = Board(conn)
    about = {
        letter.about_wish: board.get(letter.about_wish)
        for letter in notes
        if letter.about_wish is not None
    }
    will_find = words.say("note.will_find", name=names.name)
    return {
        # What the page's forms are sent with (see web).
        "token": context.token,
        # What a form says when hearth cannot be reached to send it.
        "trouble": words.say("errors.try_again"),
        "hiding": (
            None if to_hide is None else _hide_question(context, said, to_hide, known)
        ),
        "ask": _ask(context, said, Crafts(conn, context.town).waiting()),
        "write": {
            "heading": words.say("note.title", name=names.name),
            "status": f"{will_find} {words.say('note.no_links')}",
            "from": _sender_choice(
                words,
                names.keeper,
                friends,
                _written_out(conn, clock, friends),
                _midnights(clock)[1],
            ),
            "about": _about_choice(
                words, said, board.pinned(), letters.answered_pins()
            ),
            "label": words.say("note.your_note"),
            "send": words.say("note.send"),
            "max": MAX_LETTER_CHARS,
        },
        "letters": {
            **listed(
                words.say("note.between", name=names.name),
                [
                    _letter(words, said, letter, names.name, about, clock, known)
                    for letter in reversed(notes)
                ],
                words.say("note.no_notes"),
            ),
            # Each letter's link to take it down (see _hide_question).
            "hide": words.say("note.hide"),
        },
    }


def _hide_question(
    context: PageContext, said: Translated, letter: Letter, known: Mapping[str, str]
) -> Data:
    """The question whether to take a letter down, for good: what it is, what taking
    it down does (and, for a note the resident answered, that its reply goes too),
    with a way to do it and a way to keep it."""
    words, name = context.words, context.names.name
    if letter.direction == "from resident":
        title = words.say("note.hide_reply", name=name)
    elif letter.person == KEEPER:
        title = words.say("note.hide_yours")
    else:
        title = words.say("note.hide_from", friend=name_of(letter.person, known))
    said_more = [words.say("note.hide_text", name=name)]
    if letter.answered_by is not None:
        said_more.append(words.say("note.hide_reply_too", name=name))
    return {
        "letter": letter.id,
        "heading": title,
        "said": written(said, letter.text),
        "text": " ".join(said_more),
        "hideIt": words.say("note.hide_it"),
        "keep": words.say("note.keep"),
    }


def _ask(context: PageContext, said: Translated, craft: Craft | None) -> Data | None:
    """The resident's ask to learn a craft, if one is waiting, with the answers to
    give it."""
    if craft is None:
        return None
    words, name = context.words, context.names.name
    where = context.town_words.where(craft.place)
    named = said.text(craft.name)
    if where:
        like = words.say("note.would_like_at", name=name, craft=named, where=where)
    else:
        like = words.say("note.would_like", name=name, craft=named)
    evidence = said.text(craft.evidence)
    return {
        "craft": craft.id,
        "heading": words.say("note.asking", name=name),
        "like": like,
        "reason": written(said, craft.reason),
        "evidence": words.say("note.from_its_day", evidence=evidence),
        "yes": words.say("note.yes"),
        "notNow": words.say("note.not_now"),
    }


def _about_choice(
    words: Words, said: Translated, pinned: list[Pin], answered: set[int]
) -> Data | None:
    """A choice of which pin on the noticeboard a note answers, if anything is
    pinned, or else just a note (the first choice), one already answered saying so
    (`answered`, the ids of those a note has been sent about, read yet or not)."""
    if not pinned:
        return None
    marked = words.say("note.pin_answered")
    choices = [{"value": "", "label": words.say("note.just_a_note"), "answered": None}]
    choices += [
        {
            "value": str(pin.id),
            "label": words.say(
                "note.pin_option",
                kind=words.say(f"cards.board.kinds.{pin.kind}"),
                text=said.text(pin.text),
            ),
            "answered": marked if pin.id in answered else None,
        }
        for pin in pinned
    ]
    return {"legend": words.say("note.about"), "choices": choices}


def _sender_choice(
    words: Words,
    keeper: str,
    friends: list[Person],
    written_out: set[str],
    again: datetime,
) -> Data | None:
    """A choice of whom a note is from, if any friend may write: the Keeper (the
    first choice), or a friend whose invite is not revoked, so friends' notes can be
    tried on this machine. A friend who has left today's notes (`written_out`, by
    id) is shown but cannot be chosen, with when they can write again (`again`, a
    real moment)."""
    if not friends:
        return None
    options = [
        {"value": KEEPER, "label": words.say("note.you", keeper=keeper), "able": True}
    ]
    for friend in friends:
        if friend.id in written_out:
            shown = words.say(
                "note.written_out", friend=friend.username, when=real_when(words, again)
            )
            options.append({"value": friend.id, "label": shown, "able": False})
        else:
            options.append({"value": friend.id, "label": friend.username, "able": True})
    return {"label": words.say("note.from"), "options": options}


def _letter(
    words: Words,
    said: Translated,
    letter: Letter,
    name: str,
    about: dict[int, Pin | None],
    clock: Clock,
    known: Mapping[str, str],
) -> Data:
    """A note or reply, at the real time it was written, not the town's: the owner
    lives in real time; in the page's language as far as the translations go. A
    friend's note, or a reply to one, names them (`known`, everyone by internal
    key), and one the owner let through says so."""
    friend = None if letter.person == KEEPER else name_of(letter.person, known)
    reply = letter.direction == "from resident"
    if reply:
        if friend is None:
            status = words.say("note.wrote_back", name=name)
        else:
            status = words.say("note.wrote_back_to", name=name, friend=friend)
    else:
        status = _status(words, letter, clock)
        if friend is not None:
            status = words.say("note.from_friend", friend=friend, status=status)
    pin = about.get(letter.about_wish) if letter.about_wish is not None else None
    return {
        "id": letter.id,
        "at": real_moment(words, real_time(clock, letter.at)),
        "reply": reply,
        "status": status,
        "answering": (
            None
            if pin is None
            else words.say("note.answering", pin=said.text(pin.text))
        ),
        "said": written(said, letter.text),
    }


def _status(words: Words, letter: Letter, clock: Clock) -> str:
    """What became of a note to the resident: waiting to be checked, held for the
    owner, or answered, read or in the mailbox, and let through by the owner, if it
    was."""
    if letter.screening == "waiting":
        return words.say("note.waiting")
    if letter.screening == "held":
        return words.say("note.held", why=letter.screened_why or "")
    if letter.answered_at:
        status = words.say("note.answered")
    elif letter.read_at:
        read = real_when(words, real_time(clock, letter.read_at))
        status = words.say("note.read", when=read)
    else:
        status = words.say("note.in_the_mailbox")
    if letter.screening == "let through":
        return words.say("note.let_through", status=status)
    return status


def _midnights(clock: Clock) -> tuple[datetime, datetime]:
    """The real midnights, the owner's time, that began today and begin tomorrow:
    a friend's notes are counted between them."""
    today = real_clock(clock).now().astimezone().date()
    return (
        datetime.combine(today, time()).astimezone(),
        datetime.combine(today + timedelta(days=1), time()).astimezone(),
    )


def _written_out(
    conn: sqlite3.Connection, clock: Clock, friends: list[Person]
) -> set[str]:
    """The ids of the friends who have left FRIEND_NOTES_A_DAY notes today (letters
    keep the town's time, so midnight is counted from in the town's time)."""
    since = town_at(clock, _midnights(clock)[0])
    letters = Letters(conn)
    return {
        friend.id
        for friend in friends
        if letters.notes_since(friend.id, since) >= FRIEND_NOTES_A_DAY
    }


# --- What its forms do --------------------------------------------------------------


def leave_note(context: PageContext, fields: Mapping[str, str]) -> Data:
    """Leave a note (`note`) in the mailbox from `from` (the Keeper, by default, or
    a friend by their id), answering a pin on the noticeboard if `about` names one.
    A friend's invite must not be revoked, and a friend may leave FRIEND_NOTES_A_DAY
    notes a real day, starting over at midnight, the owner's time. Says it is in the
    mailbox, or, for a friend's, that it will be once it is checked; raises Refused
    if it cannot be left, saying why."""
    sender = fields.get("from", KEEPER)
    words = context.words
    conn = storage.connect(context.database)
    try:
        try:
            _leave(
                conn,
                context.clock,
                fields.get("note", ""),
                fields.get("about", ""),
                sender,
            )
        except LetterError as error:
            raise _refused(context, conn, error, sender) from error
        if sender == KEEPER:
            return {"said": words.say("note.sent")}
        # A friend's note is checked before it goes in the mailbox; the owner's is not.
        friend = name_of(sender, People(conn).known(context.names.keeper))
        return {"said": words.say("note.sent_friend", friend=friend)}
    finally:
        conn.close()


def _leave(
    conn: sqlite3.Connection, clock: Clock, text: str, about: str, sender: str
) -> Letter:
    """Leave the note, as leave_note says. Raises LetterError if it cannot."""
    if sender != KEEPER:
        _may_write(conn, clock, sender)
    about_wish = None
    if about:
        pinned = {str(pin.id): pin.id for pin in Board(conn).pinned()}
        if about not in pinned:
            raise LetterError(
                "That is no longer on the noticeboard.", reason="unpinned"
            )
        about_wish = pinned[about]
    return Letters(conn).leave(sender, clock.now(), text, about_wish)


def _may_write(conn: sqlite3.Connection, clock: Clock, sender: str) -> None:
    """Raise LetterError unless the friend whose id is `sender` may leave a note now:
    their invite is not revoked, and they have left fewer than FRIEND_NOTES_A_DAY
    since midnight, the owner's real time (letters keep the town's time)."""
    friend = People(conn).get(sender)
    if friend is None or friend.revoked_at is not None:
        raise LetterError("No friend with that invite may write.", reason="no_friend")
    if _written_out(conn, clock, [friend]):
        raise LetterError(
            f"{friend.username} has left {FRIEND_NOTES_A_DAY} notes today.",
            reason="daily_limit",
        )


def _refused(
    context: PageContext, conn: sqlite3.Connection, error: LetterError, sender: str
) -> Refused:
    """Why a note could not be left: for a friend who has left today's notes, who,
    and the real moment they can write again (and they have asked too often); for
    anything else its writer can fix, what; or else that it could not be read."""
    words, reason = context.words, error.reason
    if reason is None:
        return refusal(words, HTTPStatus.BAD_REQUEST, "status.400")
    if reason == "daily_limit":
        friend = name_of(sender, People(conn).known(context.names.keeper))
        again = real_moment(words, _midnights(context.clock)[1])
        return Refused(
            HTTPStatus.TOO_MANY_REQUESTS,
            words.parts(
                "errors.letter.daily_limit",
                friend=friend,
                most=FRIEND_NOTES_A_DAY,
                when={"time": again},
            ),
        )
    return refusal(
        words, HTTPStatus.BAD_REQUEST, f"letter.{reason}", max=MAX_LETTER_CHARS
    )


def answer_craft(context: PageContext, fields: Mapping[str, str]) -> Data:
    """Give the Keeper's answer (`answer`, one of ANSWERS) to the resident's ask to
    learn a craft (`craft`, its id), and say it is given; raises Refused if that
    answer is not one on offer or that ask is no longer waiting."""
    craft, answer = fields.get("craft", ""), fields.get("answer", "")
    answered = None
    if answer in ANSWERS and craft.isdecimal():
        conn = storage.connect(context.database)
        try:
            answered = Crafts(conn, context.town).answer(
                int(craft), ANSWERS[answer], context.clock.now()
            )
        finally:
            conn.close()
    if answered is None:
        raise refusal(context.words, HTTPStatus.CONFLICT, "ask_gone")
    return {"said": context.words.say("note.answer_given", name=context.names.name)}


def hide(context: PageContext, fields: Mapping[str, str]) -> Data:
    """Take a letter (`letter`, its id) down, for good, at the owner's word (see
    hiding), and say so; raises Refused if there is no such letter shown."""
    letter = fields.get("letter", "")
    hidden: list[int] = []
    if letter.isdecimal():
        conn = storage.connect(context.database)
        try:
            hidden = hide_letter(conn, int(letter), context.clock.now())
        finally:
            conn.close()
    if not hidden:
        raise refusal(context.words, HTTPStatus.CONFLICT, "letter_gone")
    return {"said": context.words.say("note.hidden")}
