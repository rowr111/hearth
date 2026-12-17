"""What is true for the resident right now, from the database: the conditions moves
need, what it notices and could look up, and which activities feel stale or it has
had enough of. The loop's world and the Details page both go by it.
"""

from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import date, datetime, timedelta
from functools import partial
from typing import Protocol

from hearth.mail.board import BOARD_SIZE, Board
from hearth.mail.letters import Letters
from hearth.making.works import MUSIC, PAINTING
from hearth.records import Records
from hearth.remembering.lookups import Lookups, Topic, what_to_look_up
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.needs import Needs
from hearth.resident.threads import Threads
from hearth.town.clock import (
    Clock,
    real_time,
    reflection_day,
    reflection_span,
    when_text,
)
from hearth.town.finds import Finds
from hearth.town.mending import Mending, how_far
from hearth.town.moves import Activity
from hearth.town.weather import Weather
from hearth.town.world import ChoreState, Town

# An activity other than sleep it spent over STALE_AFTER on in a day feels stale all
# the next; it has had enough of one once its last ENOUGH_IN_A_ROW were all that one.
STALE_AFTER = timedelta(hours=3)
ENOUGH_IN_A_ROW = 3


def stale_on(day: date, growth: Growth, town: Town) -> frozenset[str]:
    """The labels of the activities that feel stale on `day`: those, other than
    sleep, it spent more than STALE_AFTER on the day before."""
    start, end = reflection_span(day - timedelta(days=1))
    sleeping = town.sleep_labels()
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


def _mail(letters: Letters | None) -> Iterator[str]:
    if letters is None:
        return
    if letters.any_unread():
        yield "mail waiting"
    if letters.any_unanswered():
        yield "letter to answer"
    if letters.any_read_notes():
        yield "has notes"


def _board(board: Board | None) -> Iterator[str]:
    if board is None:
        return
    pinned = board.how_many_pinned()
    if pinned < BOARD_SIZE:
        yield "room on the board"
    if pinned:
        yield "something pinned"


def _finds(finds: Finds | None) -> Iterator[str]:
    if finds is None:
        return
    held = finds.held()
    if held is not None:
        yield "holding a find"
        if held.wrong is not None:
            yield "holding something broken"
        # Food is eaten or put back, never kept.
        yield "holding food" if held.gift == "food" else "holding something to keep"
    elif finds.any_waiting():
        # A gift waits in the willow's hollow, and its paws are free to take it.
        yield "a gift in the hollow"
    if finds.any_kept():
        yield "has finds"


def _sky(weather: Weather | None) -> Iterator[str]:
    # With no weather known, the sky counts as clear and dry.
    if weather is None or weather.clear:
        yield "clear sky"
    if weather is None or not weather.wet:
        yield "dry"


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
    finds: Finds | None = None,
) -> list[str]:
    """What it notices at a place besides its chores: mail waiting and a gift in the
    hollow, there or in sight; what is pinned, and whether answered; what it could
    look up (`to_look_up`); and what is on the shelf of half-mended things."""
    activities = town.activities_in(town.places[place])
    notices = []
    if letters is not None and letters.any_unread():
        if _reads_at(town, place, "mail"):
            notices.append("The mailbox flag is up: there is mail waiting.")
        else:
            notices.extend(
                f"From here you can see the mailbox flag is up "
                f"{town.places[key].where}: there is mail waiting."
                for key in _in_sight(town, place, "mail")
            )
    if board is not None and any(activity.writes == "pin" for activity in activities):
        pinned = board.pinned()
        if not pinned:
            notices.append("The noticeboard is empty.")
        else:
            # How many people answered each, so it can tell when it has heard enough.
            answers = letters.pin_answers() if letters is not None else {}
            items = [
                f'your {pin.kind} "{pin.text}" (pinned {when_text(pin.at, now)}, '
                f"{_answered_by(answers.get(pin.id, 0))})"
                for pin in pinned
            ]
            notices.append(f"On the noticeboard: {'; '.join(items)}.")
    if to_look_up is not None and _reads_at(town, place, "web"):
        notices.append(f"At the old terminal you could {to_look_up}.")
    if mending is not None and _reads_at(town, place, "mending"):
        shelf = mending.shelf()
        if not shelf:
            notices.append("The shelf of half-mended things is empty.")
        else:
            items = [
                f"{thing.found.name} ({thing.found.wrong}; {how_far(thing)})"
                for thing in shelf
            ]
            notices.append(f"On the shelf of half-mended things: {'; '.join(items)}.")
    if finds is not None and finds.any_waiting():
        if _reads_at(town, place, "hollow"):
            notices.append("Something is tucked in the willow's hollow.")
        else:
            notices.extend(
                "From here you can see something tucked in the willow's hollow "
                f"{town.places[key].where}."
                for key in _in_sight(town, place, "hollow")
            )
    return notices


def _answered_by(people: int) -> str:
    """How many people's answers to a pin it has read, as it is told it."""
    if people == 0:
        return "no answer read yet"
    if people == 1:
        return "answered by one person"
    return f"answered by {people} people"


def _reads_at(town: Town, place: str, reads: str) -> bool:
    """Whether something of its is read (`reads`, as an activity names it) at a
    place: its mail where the mailbox is, the willow's hollow by the stream."""
    activities = town.activities_in(town.places[place])
    return any(activity.reads == reads for activity in activities)


def _in_sight(town: Town, place: str, reads: str) -> list[str]:
    """The places in sight of `place` where `reads` is read (see _reads_at)."""
    return [key for key in town.places[place].in_sight if _reads_at(town, key, reads)]


class Able(Protocol):
    """What the resident has it in it to do right now, which only its run knows: look
    things up, read, and paint and make up tunes while the day's allowance allows."""

    def can_look_up(self) -> bool: ...

    def can_read(self) -> bool: ...

    def can_paint(self) -> bool: ...

    def can_play(self) -> bool: ...


class AbleToAll:
    """Able to do all of it (see Able), for a world with no run behind it."""

    def can_look_up(self) -> bool:
        return True

    def can_read(self) -> bool:
        return True

    def can_paint(self) -> bool:
        return True

    def can_play(self) -> bool:
        return True


class Situation:
    """What is true for the resident right now, from `records` (without a table, what
    it would say is not true), `able`, the `weather` now and its `needs`."""

    def __init__(
        self,
        town: Town,
        clock: Clock,
        records: Records,
        able: Able | None = None,
        weather: Callable[[], Weather | None] = lambda: None,
        needs: Needs | None = None,
    ) -> None:
        self.town = town
        self.clock = clock
        self.records = records
        self.able = able if able is not None else AbleToAll()
        self._weather = weather
        self.needs = needs
        # Whether the diary has an entry from an earlier day (once true, always).
        self._older_diary = False
        # The activities that feel stale, worked out once a day: (day, labels).
        self._stale_on: tuple[date, frozenset[str]] | None = None

    def conditions(self) -> frozenset[str]:
        """Which conditions (see moves.CONDITIONS) are true right now."""
        return frozenset(self._conditions())

    def _conditions(self) -> Iterator[str]:
        now = self.clock.now()
        if self.older_diary(reflection_day(now)):
            yield "older diary"
        if self.to_look_up() is not None:
            yield "something to look up"
        yield from self._making(now)
        yield from _mail(self.records.letters)
        yield from _board(self.records.board)
        yield from _finds(self.records.finds)
        yield from _sky(self._weather())

    def _making(self, now: datetime) -> Iterator[str]:
        """Whether it may write, read, paint or play more today, and what it made."""
        works, shelf = self.records.works, self.records.shelf
        if shelf is not None and self.able.can_read() and shelf.room_to_read(now):
            yield "room to read"
        if works is None:
            return
        real = partial(real_time, self.clock)
        if works.room_today(now):
            yield "room to write"
        if works.any_writing():
            yield "has works"
        if works.room_to_paint(now, real) and self.able.can_paint():
            yield "room to paint"
        if works.room_to_play(now, real) and self.able.can_play():
            yield "room to play"
        if works.any_shown(PAINTING):
            yield "paintings hung"
        if works.any_shown(MUSIC):
            yield "tunes in the jukebox"

    def extras(self, place: str) -> Sequence[Activity]:
        """What its own crafts add to a place, by the place's key."""
        crafts = self.records.crafts
        return crafts.activities_at(place) if crafts is not None else ()

    def weather(self) -> Weather | None:
        return self._weather()

    def chores(self) -> Mapping[str, ChoreState]:
        chores = self.records.chores
        return chores.states(self.clock.now()) if chores is not None else {}

    def stale(self) -> frozenset[str]:
        """The labels of the activities that feel stale today, after yesterday (see
        stale_on)."""
        growth = self.records.growth
        if growth is None:
            return frozenset()
        today = reflection_day(self.clock.now())
        if self._stale_on is None or self._stale_on[0] != today:
            self._stale_on = (today, stale_on(today, growth, self.town))
        return self._stale_on[1]

    def enough(self) -> frozenset[str]:
        """The label of the activity it has had enough of for now, if any (see
        had_enough)."""
        return had_enough(self.needs.recent) if self.needs is not None else frozenset()

    def notices(self, place: str) -> Sequence[str]:
        """What it notices at a place besides its chores (see place_notices)."""
        topic = self.to_look_up()
        return place_notices(
            self.town,
            place,
            self.records.letters,
            self.records.board,
            self.clock.now(),
            what_to_look_up(topic) if topic is not None else None,
            self.records.mending,
            self.records.finds,
        )

    def older_diary(self, today: date) -> bool:
        """Whether the diary has an entry from a day before `today`, to reread."""
        # Once true, always: the folder need not be looked through again.
        diary = self.records.diary
        if not self._older_diary and diary is not None:
            self._older_diary = diary.has_entries_before(today)
        return self._older_diary

    def to_look_up(self) -> Topic | None:
        """What it could look up at the old terminal now; nothing when it cannot look
        things up, so the terminal is neither offered nor noticed."""
        if not self.able.can_look_up():
            return None
        return to_look_up(
            self.records.lookups,
            self.records.threads,
            self.records.interests,
            self.clock.now(),
        )
