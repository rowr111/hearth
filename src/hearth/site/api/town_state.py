"""What the Town page is told every second or so: where the resident is and what it
is doing, in plain words, whether it is asleep, whether mail is waiting, the town's
hour, the weather, and when it last chose what to do next (for the thought bubble).
(A page left open across a change to hearth's files loads itself again by the
frame's version, see frame.) While it is in an indoor place it is told which, and
what it is doing there, so the page can show the room with it at that activity's
spot; and how the chores stand and how many finds it has kept, which the room
shows; what is pinned on the noticeboard, which the town shows; what hangs in
the gallery's frames, which its room shows; and the tune it put on from the
gallery's bench, which the page plays.

It is read from what the loop saved and from the database, read-only, so watching
never affects the resident. While it walks, the walk's start and end are given in
real time (milliseconds since 1970, as the browser counts), so the page can move it
smoothly along the way between one asking and the next. The hour is the town's, as
the town clock tells it, so the page's day and night match the resident's own; the
weather is the real weather it last heard, while that still counts.
"""

from datetime import datetime
from typing import Any

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.making.works import FRAMES, PAINTING, Works
from hearth.remembering.thoughts import Thoughts
from hearth.site.api.shared import known_weather, picture_address
from hearth.site.context import PageContext, connect_read_only
from hearth.state import load_state, on_the_bench
from hearth.town.chores import Chores
from hearth.town.clock import Clock, real_clock, real_time, to_local
from hearth.town.finds import Finds
from hearth.town.moves import Activity, Go
from hearth.town.world import Town


def town_state(context: PageContext) -> dict[str, Any]:
    """The resident's state as the Town page draws it: `place` is where it is (the
    place it set out from, while it walks), `doing` says what it is doing, `walk`
    is the walk under way, if any, with its start and end in real time, and `mail`
    says whether mail is waiting. `hour` is the town's local hour, with its
    fraction, and `weather` the kind of weather and how windy it is, or None while
    the weather is not known. `thought` is when it
    last chose what to do next, in real time, or None before it ever has: the page
    shows a thought bubble over it for a moment when that is new.

    `inside` is the key of the indoor place it is in, or None while it is outdoors
    or walking (a walk always shows on the town), and `activity` the label of what
    it is doing, or None when nothing is under way or it is walking. `chores` says
    how each chore stands ("going", "low" or "out", see chores), `finds` how
    many things it has kept, `pins` the ids of what is pinned on the
    noticeboard, for the page to show them, and to tell what is new to it, and
    `frames` the picture hanging in each of the gallery's frames, left to right,
    by its address, or None for an empty frame, for the room to paint.

    `jukebox` is the tune it put on from the gallery's bench, while it listens:
    the tune's number (see played_work), and when it sat down, in real time, which
    tells one sitting from the next, so the page plays it once; or None."""
    now = context.clock.now()
    conn = connect_read_only(context.database)
    try:
        world_state, _ = load_state(conn, context.town)
        underway = world_state.underway if world_state is not None else None
        chosen = on_the_bench(conn, underway)
        mail = bool(Letters(conn).unread())
        pins = [pin.id for pin in Board(conn).pinned()]
        weather = known_weather(conn, real_clock(context.clock).now())
        latest = Thoughts(conn).latest(1)
        chores = Chores(conn, context.town).states(now)
        finds = len(Finds(conn, ()).kept())
        hanging = Works(conn).shown(PAINTING)
    finally:
        conn.close()
    local = to_local(now)
    around = {
        "chores": chores,
        "finds": finds,
        "frames": [
            picture_address(hanging[frame].id) if frame in hanging else None
            for frame in range(1, FRAMES + 1)
        ],
        "pins": pins,
        "thought": _real_ms(context.clock, latest[0].at) if latest else None,
        "hour": local.hour + local.minute / 60 + local.second / 3600,
        "weather": (
            {"kind": weather.kind, "wind": weather.windiness}
            if weather is not None
            else None
        ),
    }
    name = context.resident.name
    if world_state is None:
        return {
            "place": context.town.start,
            "doing": f"{name} is just waking up.",
            "asleep": False,
            "walk": None,
            "inside": _indoors(context.town, context.town.start),
            "activity": None,
            "mail": mail,
            "jukebox": None,
            **around,
        }
    move = underway.move if underway is not None else None
    jukebox = None
    if chosen is not None and isinstance(move, Activity) and move.reads == "jukebox":
        jukebox = {"tune": chosen.work, "from": _real_ms(context.clock, chosen.at)}
    walk = None
    if underway is not None and isinstance(move, Go):
        walk = {
            "from": world_state.location,
            "to": move.destination,
            "start": _real_ms(context.clock, underway.started_at),
            "end": _real_ms(context.clock, underway.ends_at),
        }
    place = context.town.places[world_state.location]
    return {
        "place": world_state.location,
        "doing": f"{name} is {move.doing}." if move else f"{name} is {place.where}.",
        "asleep": isinstance(move, Activity) and move.sleep,
        "walk": walk,
        "inside": None if walk else _indoors(context.town, world_state.location),
        "activity": move.label if isinstance(move, Activity) else None,
        "mail": mail,
        "jukebox": jukebox,
        **around,
    }


def _indoors(town: Town, key: str) -> str | None:
    """The place's key if it is indoors, else None."""
    place = town.places.get(key)
    return key if place is not None and not place.outdoors else None


def _real_ms(clock: Clock, moment: datetime) -> int:
    """A town moment as the real moment it was or will be, in milliseconds."""
    return round(real_time(clock, moment).timestamp() * 1000)
