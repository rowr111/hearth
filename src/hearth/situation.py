"""What is true for the resident right now, worked out from what is in the database:
the conditions moves need, what it notices at a place besides its chores, what it
could look up, which activities feel stale today, and which it has had enough of for
now. The loop's world goes by these, and the Details page's does too, so what the
page says it is told is what it is told.
"""

from collections.abc import Sequence
from datetime import date, datetime, timedelta

from hearth.mail.board import BOARD_SIZE, Board
from hearth.mail.letters import Letters
from hearth.remembering.lookups import Lookups, Topic
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.threads import Threads
from hearth.town.clock import reflection_span, when_text
from hearth.town.finds import Finds
from hearth.town.mending import Mending, how_far
from hearth.town.weather import Weather
from hearth.town.world import Town

# The repetition guard. An activity, other than sleep, it spent more than STALE_AFTER
# on in a day feels stale all the next day (the loop then eases needs less for it,
# see its STALE_EASE). And it has had enough of an activity for now once its last
# ENOUGH_IN_A_ROW finished activities were all that one: a backstop, until it does
# something else.
STALE_AFTER = timedelta(hours=3)
ENOUGH_IN_A_ROW = 3


def stale_on(day: date, growth: Growth, town: Town) -> frozenset[str]:
    """The labels of the activities that feel stale on `day`: those, other than
    sleep, it spent more than STALE_AFTER on the day before."""
    start, end = reflection_span(day - timedelta(days=1))
    sleeping = {
        activity.label
        for place in town.places.values()
        for activity in town.activities_in(place)
        if activity.sleep
    }
    return frozenset(
        label
        for label, spent in growth.time_spent(start, end).items()
        if spent > STALE_AFTER and label not in sleeping
    )


def had_enough(recent: Sequence[str]) -> frozenset[str]:
    """The label of the activity it has had enough of for now, if any: the one its
    last ENOUGH_IN_A_ROW finished activities all were."""
    last = list(recent[-ENOUGH_IN_A_ROW:])
    if len(last) == ENOUGH_IN_A_ROW and len(set(last)) == 1:
        return frozenset(last[:1])
    return frozenset()


def conditions_now(
    older_diary: bool,
    letters: Letters | None,
    board: Board | None,
    finds: Finds | None,
    weather: Weather | None,
    something_to_look_up: bool = False,
    room_to_write: bool = False,
    has_works: bool = False,
    room_to_read: bool = False,
    room_to_paint: bool = False,
    room_to_play: bool = False,
    paintings_hung: bool = False,
    tunes_in_jukebox: bool = False,
) -> frozenset[str]:
    """Which conditions are true right now, from what is in the database, for the
    loop's world and the Details page's alike. `older_diary` is whether the diary
    has an entry from an earlier day, `something_to_look_up` whether it could look
    something up now (see to_look_up), `room_to_write` whether it may write more of
    its own today, `has_works` whether it has written anything of its own (see
    making.works), `room_to_read` whether there are books on the shelf and it may
    read more today (see reading.books), `room_to_paint` whether it may paint more
    today, and has it in it to (see making.paintings, and thinking.painting's
    Painter.can_paint), and `room_to_play` whether it may make up more tunes today,
    and has it in it to (see making.tunes, and thinking.composing's
    Composer.can_play). `paintings_hung` is whether any of its paintings hang in
    the gallery's frames, and `tunes_in_jukebox` whether any of its tunes are in
    the jukebox, to take in from the gallery's bench (see loop.gallery)."""
    conditions = set()
    if older_diary:
        conditions.add("older diary")
    if something_to_look_up:
        conditions.add("something to look up")
    if room_to_write:
        conditions.add("room to write")
    if has_works:
        conditions.add("has works")
    if room_to_read:
        conditions.add("room to read")
    if room_to_paint:
        conditions.add("room to paint")
    if room_to_play:
        conditions.add("room to play")
    if paintings_hung:
        conditions.add("paintings hung")
    if tunes_in_jukebox:
        conditions.add("tunes in the jukebox")
    if letters is not None and letters.unread():
        conditions.add("mail waiting")
    if letters is not None and letters.unanswered():
        conditions.add("letter to answer")
    if letters is not None and letters.read_notes():
        conditions.add("has notes")
    if board is not None:
        pinned = len(board.pinned())
        if pinned < BOARD_SIZE:
            conditions.add("room on the board")
        if pinned:
            conditions.add("something pinned")
    if finds is not None:
        held = finds.held()
        if held is not None:
            conditions.add("holding a find")
            if held.wrong is not None:
                conditions.add("holding something broken")
        if finds.kept():
            conditions.add("has finds")
    # With no weather known, the sky counts as clear and dry.
    if weather is None or weather.clear:
        conditions.add("clear sky")
    if weather is None or not weather.wet:
        conditions.add("dry")
    return frozenset(conditions)


def to_look_up(
    lookups: Lookups | None,
    threads: Threads | None,
    interests: Interests | None,
    now: datetime,
) -> Topic | None:
    """What it could look up at the old terminal now: something waiting to be
    looked up, if it may sit there now (see lookups)."""
    if lookups is None or not lookups.due(now):
        return None
    return lookups.next_topic(now, threads, interests)


def place_notices(
    town: Town,
    place: str,
    letters: Letters | None,
    board: Board | None,
    now: datetime,
    to_look_up: str | None = None,
    mending: Mending | None = None,
) -> list[str]:
    """What it notices at a place besides its chores, so it can see without doing
    anything: where the mailbox is (where it reads its mail), that mail is waiting,
    if it is, and from a place with the mailbox's place in sight, that its flag is
    up there; where the noticeboard is (where it can pin things), what is pinned on
    it, each with when and whether it has read an answer to it; where the old
    terminal is, what it could look up there, if anything (`to_look_up`, see
    what_to_look_up); and where the shelf of half-mended things is (where it looks
    them over), what is on it, each with what is wrong with it and how far along it
    is (see `mending`)."""
    activities = town.activities_in(town.places[place])
    notices = []
    if letters is not None and letters.unread():
        if _has_mailbox(town, place):
            notices.append("The mailbox flag is up: there is mail waiting.")
        else:
            seen = [
                key for key in town.places[place].in_sight if _has_mailbox(town, key)
            ]
            notices.extend(
                f"From here you can see the mailbox flag is up "
                f"{town.places[key].where}: there is mail waiting."
                for key in seen
            )
    if board is not None and any(activity.writes == "pin" for activity in activities):
        pinned = board.pinned()
        if not pinned:
            notices.append("The noticeboard is empty.")
        else:
            items = [
                f'your {pin.kind} "{pin.text}" (pinned {when_text(pin.at, now)}, '
                f"{'answered' if pin.answered_at else 'no answer read yet'})"
                for pin in pinned
            ]
            notices.append(f"On the noticeboard: {'; '.join(items)}.")
    if to_look_up is not None and any(
        activity.reads == "web" for activity in activities
    ):
        notices.append(f"At the old terminal you could {to_look_up}.")
    if mending is not None and any(
        activity.reads == "mending" for activity in activities
    ):
        shelf = mending.shelf()
        if not shelf:
            notices.append("The shelf of half-mended things is empty.")
        else:
            items = [
                f"{thing.found.name} ({thing.found.wrong}; {how_far(thing)})"
                for thing in shelf
            ]
            notices.append(f"On the shelf of half-mended things: {'; '.join(items)}.")
    return notices


def _has_mailbox(town: Town, place: str) -> bool:
    """Whether its mail can be read at a place: where the mailbox is."""
    activities = town.activities_in(town.places[place])
    return any(activity.reads == "mail" for activity in activities)
