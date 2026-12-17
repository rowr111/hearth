"""The note page, the owner's alone: the resident's ask to learn a craft, if one is
waiting; the form to leave a note, from the owner or, to try friends' notes on this
machine, as a friend; the conversations, the owner's first; whether to take a letter
down; and what its forms do."""

import sqlite3
from collections.abc import Mapping
from datetime import datetime
from http import HTTPStatus

from hearth.mail.board import Board
from hearth.mail.hiding import hide_letter
from hearth.mail.letters import MAX_LETTER_CHARS, Letter, LetterError, Letters
from hearth.mail.people import KEEPER, People, Person, name_of
from hearth.resident.crafts import Craft, Crafts
from hearth.site.api.shared.mail import (
    Conversations,
    note_form,
    notes_again,
    write_back,
)
from hearth.site.api.shared.page import (
    Data,
    Page,
    Refused,
    form_id,
    forms,
    page_data,
    real_moment,
    refusal,
    written,
)
from hearth.site.context import PageContext
from hearth.site.when import real_in, real_when
from hearth.site.words import Words
from hearth.town.clock import real_clock

# The answers the owner can give an ask to learn a craft.
ANSWERS = {"yes": True, "no": False}


def note(context: PageContext, hiding: str = "", month: str = "") -> Data:
    """The note page's data. `hiding` is the id of a letter to ask whether to take
    down, if it is still shown; `month` names the month ("2026-11") whose
    conversations are open in each list's earlier ones."""
    return page_data(context, _note_page, hiding, month)


def _note_page(page: Page, hiding: str, month: str) -> Data:
    context, conn, words, names = page.context, page.conn, page.words, page.names
    letters = Letters(conn)
    hiding_id = form_id(hiding)
    to_hide = letters.get(hiding_id) if hiding_id is not None else None
    friends = [p for p in People(conn).everyone() if p.revoked_at is None]
    will_find = words.say("note.will_find", name=names.name)
    # Written back in as the friend whose it is, on this machine alone.
    as_friends = (
        {}
        if context.viewer.door
        else {friend.id: write_back(words, sender=friend.id) for friend in friends}
    )
    return {
        **forms(context),
        "hiding": None if to_hide is None else _hide_question(page, to_hide),
        "ask": _ask(page, Crafts(conn, context.town).waiting()),
        "write": note_form(
            page,
            will_find,
            KEEPER,
            # Whom it is from: at the front door, the owner writes only as themselves.
            sender=None
            if context.viewer.door
            else _sender_choice(
                words,
                names.keeper,
                friends,
                {
                    friend.id: again
                    for friend in friends
                    if (again := notes_again(context, conn, friend.id)) is not None
                },
            ),
            # The owner can always write now.
            again=None,
        ),
        "yours": Conversations(
            page, yours=KEEPER, write={KEEPER: write_back(words)}
        ).shown(
            words.say("conversations.yours", name=names.name),
            words.say("conversations.none_yours", name=names.name),
            month,
        ),
        "letters": Conversations(page, besides=KEEPER, write=as_friends).shown(
            words.say("conversations.others"),
            words.say("conversations.none_others"),
            month,
        ),
        # Each letter's link to take it down (see _hide_question).
        "hide": words.say("note.hide"),
    }


def _hide_question(page: Page, letter: Letter) -> Data:
    """The question whether to take a letter down for good: what it is, what that
    does (a note's reply goes too), and the answers."""
    words, name = page.words, page.names.name
    if letter.direction == "from resident":
        title = words.say("note.hide_reply", name=name)
    elif letter.person == KEEPER:
        title = words.say("note.hide_yours")
    else:
        title = words.say("note.hide_from", friend=name_of(letter.person, page.known))
    said_more = [words.say("note.hide_text", name=name)]
    if letter.answered_by is not None:
        said_more.append(words.say("note.hide_reply_too", name=name))
    return {
        "letter": letter.id,
        "heading": title,
        "said": written(page.said, letter.text),
        "text": " ".join(said_more),
        "hideIt": words.say("note.hide_it"),
        "keep": words.say("note.keep"),
    }


def _ask(page: Page, craft: Craft | None) -> Data | None:
    """The resident's ask to learn a craft, if one is waiting, with the answers to
    give it."""
    if craft is None:
        return None
    words, name, said = page.words, page.names.name, page.said
    where = page.context.town_words.where(craft.place)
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


def _sender_choice(
    words: Words,
    keeper: str,
    friends: list[Person],
    again: Mapping[str, datetime],
) -> Data | None:
    """Whom a note is from, if any friend may write: the Keeper first, or a friend
    whose invite stands, to try friends' notes here. One who has left the day's notes
    (in `again`, with when they can write again) is shown but cannot be chosen."""
    if not friends:
        return None
    options = [
        {"value": KEEPER, "label": words.say("note.you", keeper=keeper), "able": True}
    ]
    for friend in friends:
        if friend.id in again:
            when = real_when(words, again[friend.id])
            shown = words.say("note.written_out", friend=friend.username, when=when)
            options.append({"value": friend.id, "label": shown, "able": False})
        else:
            options.append({"value": friend.id, "label": friend.username, "able": True})
    return {"label": words.say("note.from"), "options": options}


# --- What its forms do --------------------------------------------------------------


def leave_note(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Leave a note (`note`) from `from` (the Keeper by default, or a friend by id):
    in the conversation `conversation` names, or else beginning one, answering the
    pin `about` names if they have not already. A friend's invite must stand, and a
    friend may leave only so many notes a real day (see notes_again). Says it is in
    the mailbox, or, for a friend's, that it will be once checked; a friend at the
    front door is also given the note's id and what to say once it is checked.
    Raises Refused, saying why, if it cannot be left."""
    sender = fields.get("from", KEEPER)
    words = context.words
    try:
        left = _leave(
            context,
            conn,
            fields.get("note", ""),
            fields.get("about", ""),
            fields.get("conversation", ""),
            sender,
        )
    except LetterError as error:
        raise _refused(context, conn, error, sender) from error
    if sender == KEEPER:
        return {"said": words.say("note.sent")}
    # A friend's note is checked before it goes in the mailbox; the owner's is not.
    if context.viewer.friend == sender:
        # Said to the friend themselves, who left it at the front door.
        return {
            "said": words.say("note.sent_yours"),
            "letter": left.id,
            "checked": words.say("note.checked_yours"),
        }
    friend = name_of(sender, People(conn).known(context.names.keeper))
    return {"said": words.say("note.sent_friend", friend=friend)}


def _leave(
    context: PageContext,
    conn: sqlite3.Connection,
    text: str,
    about: str,
    conversation: str,
    sender: str,
) -> Letter:
    """Leave the note, as leave_note says. Raises LetterError if it cannot."""
    if sender != KEEPER:
        _may_write(context, conn, sender)
    letters = Letters(conn)
    about_wish = None
    if about:
        pinned = {str(pin.id): pin.id for pin in Board(conn).pinned()}
        if about not in pinned:
            raise LetterError(
                "That is no longer on the noticeboard.", reason="unpinned"
            )
        about_wish = pinned[about]
        if about_wish in letters.pin_conversations(sender):
            raise LetterError(
                "The writer has answered that already.", reason="answered_already"
            )
    within = None
    if conversation:
        within = form_id(conversation)
        if within is None:
            raise LetterError("That is not a conversation.")
    return letters.leave(sender, context.clock.now(), text, about_wish, within)


def _may_write(context: PageContext, conn: sqlite3.Connection, sender: str) -> None:
    """Raise LetterError unless the friend `sender` may leave a note now: their
    invite stands, and they have left fewer than the most in the last real day."""
    friend = People(conn).friend(sender)
    if friend is None:
        raise LetterError("No friend with that invite may write.", reason="no_friend")
    if notes_again(context, conn, friend.id) is not None:
        most = context.friends.notes
        raise LetterError(
            f"{friend.username} has left {most} notes in the last day.",
            reason="daily_limit",
        )


def _refused(
    context: PageContext, conn: sqlite3.Connection, error: LetterError, sender: str
) -> Refused:
    """Why a note could not be left: for a friend over the day's notes, when they
    can write again (to the friend themselves, in how many hours); for anything else
    its writer can fix, what; or else that it could not be read."""
    words, reason = context.words, error.reason
    if reason is None:
        return refusal(words, HTTPStatus.BAD_REQUEST, "status.400")
    if reason == "daily_limit":
        now = real_clock(context.clock).now()
        again = notes_again(context, conn, sender) or now
        if context.viewer.friend == sender:
            return Refused(
                HTTPStatus.TOO_MANY_REQUESTS,
                words.parts(
                    "errors.letter.daily_limit_yours",
                    count=context.friends.notes,
                    when=real_in(words, again, now),
                ),
            )
        friend = name_of(sender, People(conn).known(context.names.keeper))
        return Refused(
            HTTPStatus.TOO_MANY_REQUESTS,
            words.parts(
                "errors.letter.daily_limit",
                friend=friend,
                count=context.friends.notes,
                when={"time": real_moment(words, again)},
            ),
        )
    return refusal(
        words, HTTPStatus.BAD_REQUEST, f"letter.{reason}", max=MAX_LETTER_CHARS
    )


def answer_craft(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Give the Keeper's answer (`answer`, one of ANSWERS) to the resident's ask to
    learn a craft (`craft`, its id), through `conn`, and say it is given; raises
    Refused if that answer is not one on offer or that ask is no longer waiting."""
    craft, answer = form_id(fields.get("craft", "")), fields.get("answer", "")
    answered = None
    if answer in ANSWERS and craft is not None:
        answered = Crafts(conn, context.town).answer(
            craft, ANSWERS[answer], context.clock.now()
        )
    if answered is None:
        raise refusal(context.words, HTTPStatus.CONFLICT, "ask_gone")
    return {"said": context.words.say("note.answer_given", name=context.names.name)}


def hide(
    context: PageContext, conn: sqlite3.Connection, fields: Mapping[str, str]
) -> Data:
    """Take a letter (`letter`) down for good, at the owner's word (see hiding), and
    say so; raises Refused if no such letter is shown."""
    letter = form_id(fields.get("letter", ""))
    hidden: list[int] = []
    if letter is not None:
        hidden = hide_letter(conn, letter, context.clock.now())
    if not hidden:
        raise refusal(context.words, HTTPStatus.CONFLICT, "letter_gone")
    return {"said": context.words.say("note.hidden")}
