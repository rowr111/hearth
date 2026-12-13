"""What is true for the resident right now, worked out from what is in the database:
the conditions moves need, what it notices at a place besides its chores, what it
could look up, which activities feel stale today, and which it has had enough of for
now. The loop's world goes by these, through a Situation, and the Details page's
does too, through one built the same way, so what the page says it is told is what
it is told.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
from typing import Protocol

from hearth.mail.board import BOARD_SIZE, Board
from hearth.mail.letters import Letters
from hearth.making.works import MUSIC, PAINTING, Works
from hearth.reading.books import Shelf
from hearth.remembering.diary import Diary
from hearth.remembering.lookups import Lookups, Topic, what_to_look_up
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.interests import Interests
from hearth.resident.needs import Needs
from hearth.resident.threads import Threads
from hearth.town.chores import Chores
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
            # Food is eaten or put back, never kept.
            if held.gift == "food":
                conditions.add("holding food")
            else:
                conditions.add("holding something to keep")
        elif finds.waiting():
            # A gift waits in the willow's hollow, and its paws are free to take it.
            conditions.add("a gift in the hollow")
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
    finds: Finds | None = None,
) -> list[str]:
    """What it notices at a place besides its chores, so it can see without doing
    anything: where the mailbox is (where it reads its mail), that mail is waiting,
    if it is, and from a place with the mailbox's place in sight, that its flag is
    up there; where the noticeboard is (where it can pin things), what is pinned on
    it, each with when and whether it has read an answer to it; where the old
    terminal is, what it could look up there, if anything (`to_look_up`, see
    what_to_look_up); where the shelf of half-mended things is (where it looks
    them over), what is on it, each with what is wrong with it and how far along it
    is (see `mending`); and where the willow's hollow is (where it takes gifts
    out), that something is tucked in it, if a gift waits there (see `finds`), and
    from a place with the hollow's place in sight, that something is tucked
    there."""
    activities = town.activities_in(town.places[place])
    notices = []
    if letters is not None and letters.unread():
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
    if finds is not None and finds.waiting():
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
    """What the resident has it in it to do right now, which only its run knows
    (the loop answers, for its world and the Details page's alike): look things up
    at the old terminal and read from the den's bookshelf, with something that
    does (a looker, a reader); and paint at the easel and make up tunes at the
    keyboard, with something that does, its paintings checked, and the day's
    allowance allowing it (see thinking.painting's Painter.can_paint and
    thinking.composing's Composer.can_play)."""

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


@dataclass(frozen=True, slots=True)
class Tables:
    """The tables what is true for the resident is worked out from, each if it is
    kept: without one, what it would say is not true."""

    letters: Letters | None = None
    board: Board | None = None
    finds: Finds | None = None
    works: Works | None = None
    mending: Mending | None = None
    crafts: Crafts | None = None
    chores: Chores | None = None
    shelf: Shelf | None = None
    lookups: Lookups | None = None
    threads: Threads | None = None
    interests: Interests | None = None
    growth: Growth | None = None


class Situation:
    """What is true for the resident right now, as its world asks (see town.world's
    Circumstances), worked out from `tables` the same way for the loop's world and
    the Details page's: `able` says what it has it in it to do (without one, all
    of it), `diary` holds its entries, `weather` finds the weather now, and
    `needs` are its needs, with what it did last (for what it has had enough of).
    """

    def __init__(
        self,
        town: Town,
        clock: Clock,
        tables: Tables,
        able: Able | None = None,
        diary: Diary | None = None,
        weather: Callable[[], Weather | None] = lambda: None,
        needs: Needs | None = None,
    ) -> None:
        self.town = town
        self.clock = clock
        self.tables = tables
        self.able = able if able is not None else AbleToAll()
        self.diary = diary
        self._weather = weather
        self.needs = needs
        # Whether the diary has an entry from an earlier day (once true, always).
        self._older_diary = False
        # The activities that feel stale, worked out once a day: (day, labels).
        self._stale_on: tuple[date, frozenset[str]] | None = None

    def conditions(self) -> frozenset[str]:
        """Which conditions are true right now (see conditions_now)."""
        now = self.clock.now()
        tables, works, shelf = self.tables, self.tables.works, self.tables.shelf
        real = partial(real_time, self.clock)
        return conditions_now(
            self.older_diary(reflection_day(now)),
            tables.letters,
            tables.board,
            tables.finds,
            self._weather(),
            something_to_look_up=self.to_look_up() is not None,
            room_to_write=works is not None and works.room_today(now),
            has_works=works is not None and bool(works.latest(1)),
            room_to_read=(
                shelf is not None and self.able.can_read() and shelf.room_to_read(now)
            ),
            room_to_paint=(
                works is not None
                and works.room_to_paint(now, real)
                and self.able.can_paint()
            ),
            room_to_play=(
                works is not None
                and works.room_to_play(now, real)
                and self.able.can_play()
            ),
            paintings_hung=works is not None and bool(works.shown(PAINTING)),
            tunes_in_jukebox=works is not None and bool(works.shown(MUSIC)),
        )

    def extras(self, place: str) -> Sequence[Activity]:
        """What its own crafts add to a place, by the place's key."""
        crafts = self.tables.crafts
        return crafts.activities_at(place) if crafts is not None else ()

    def weather(self) -> Weather | None:
        return self._weather()

    def chores(self) -> Mapping[str, ChoreState]:
        chores = self.tables.chores
        return chores.states(self.clock.now()) if chores is not None else {}

    def stale(self) -> frozenset[str]:
        """The labels of the activities that feel stale today, after yesterday (see
        stale_on)."""
        growth = self.tables.growth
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
            self.tables.letters,
            self.tables.board,
            self.clock.now(),
            what_to_look_up(topic) if topic is not None else None,
            self.tables.mending,
            self.tables.finds,
        )

    def older_diary(self, today: date) -> bool:
        """Whether the diary has an entry from a day before `today`, to reread."""
        # Once there is an entry from an earlier day there always is, so the diary's
        # folder need not be looked through again.
        if not self._older_diary and self.diary is not None:
            self._older_diary = self.diary.has_entries_before(today)
        return self._older_diary

    def to_look_up(self) -> Topic | None:
        """What it could look up at the old terminal now (see to_look_up); nothing
        when it cannot look things up, so the terminal is not offered, nor
        noticed."""
        if not self.able.can_look_up():
            return None
        return to_look_up(
            self.tables.lookups,
            self.tables.threads,
            self.tables.interests,
            self.clock.now(),
        )
