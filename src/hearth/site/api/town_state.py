"""What the Town page is told every second or so: where the resident is and what it
is doing, whether mail or a gift waits, the town's hour and weather, and what the
rooms and the noticeboard show. It is read from what the loop saved and from the
database, read-only, so watching never affects the resident. Moments are in real
time (milliseconds since 1970, as the browser counts), so the page can move a walk
smoothly between one asking and the next.
"""

from datetime import datetime
from typing import Any

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.making.works import Works
from hearth.remembering.thoughts import Thoughts
from hearth.site.api.shared import in_frames, known_weather, picture_address
from hearth.site.context import PageContext, read_only
from hearth.state import load_state, on_the_bench
from hearth.town.chores import Chores
from hearth.town.clock import Clock, real_clock, real_time, to_local
from hearth.town.finds import Finds
from hearth.town.moves import Activity, Go
from hearth.town.world import Town


def town_state(context: PageContext) -> dict[str, Any]:
    """The resident's state as the Town page draws it, the same in every language
    and view. `place` is where it is (where it set out from, while it walks), and
    `walk` the walk under way, if any. `inside` is the indoor place it is in, or
    None outdoors or walking, and `activity` what it is doing, or None. `mail` and
    `gift` say whether mail, or a gift in the willow's hollow, waits; `hour` is the
    town's local hour, with its fraction; `weather` the weather's kind and wind, or
    None while not known; `thought` when it last chose what to do, for the thought
    bubble. `chores` is how each chore stands, `finds` how many things it has kept,
    `pins` the ids on the noticeboard, and `frames` the picture in each of the
    gallery's frames, left to right, or None. `jukebox` is the tune it put on from
    the gallery's bench, by number, and when it sat down, so the page plays it
    once; or None."""
    now = context.clock.now()
    with read_only(context) as conn:
        world_state, _ = load_state(conn, context.town)
        underway = world_state.underway if world_state is not None else None
        chosen = on_the_bench(conn, underway)
        mail = Letters(conn).any_unread()
        pins = [pin.id for pin in Board(conn).pinned()]
        weather = known_weather(conn, real_clock(context.clock).now())
        latest = Thoughts(conn).latest(1)
        chores = Chores(conn, context.town).states(now)
        found = Finds(conn, ())
        finds = found.how_many_kept()
        gift = found.any_waiting()
        frames = in_frames(Works(conn), lambda work: picture_address(work.id))
    local = to_local(now)
    around = {
        "chores": chores,
        "finds": finds,
        "gift": gift,
        "frames": frames,
        "pins": pins,
        "thought": _real_ms(context.clock, latest[0].at) if latest else None,
        "hour": local.hour + local.minute / 60 + local.second / 3600,
        "weather": (
            {"kind": weather.kind, "wind": weather.windiness}
            if weather is not None
            else None
        ),
    }
    if world_state is None:
        return {
            "place": context.town.start,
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
    return {
        "place": world_state.location,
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
