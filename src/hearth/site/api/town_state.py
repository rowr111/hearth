"""What the Town page is told every second or so: where the resident is, what it does,
what waits and what the town shows, its moments in real milliseconds, as browsers count.
"""

from datetime import datetime
from typing import Any

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.making.works import Works
from hearth.remembering.thoughts import Thoughts
from hearth.site.api.shared.works import in_frames, picture_address
from hearth.site.context import PageContext, read_only
from hearth.state import known_weather, load_state, on_the_bench
from hearth.town.chores import Chores
from hearth.town.clock import Clock, to_local
from hearth.town.finds import Finds
from hearth.town.moves import Activity, Go
from hearth.town.world import Town


def town_state(context: PageContext) -> dict[str, Any]:
    """The resident's state as the Town page draws it, the same in every language and
    view: while it walks, `place` is where it set out from and `inside` None; `hour`
    has its fraction; `thought` is its latest choice; `jukebox`, the bench's tune."""
    now = context.clock.now()
    with read_only(context) as conn:
        world_state, _ = load_state(conn, context.town)
        underway = world_state.underway if world_state is not None else None
        chosen = on_the_bench(conn, underway)
        mail = Letters(conn).any_unread()
        pins = [pin.id for pin in Board(conn).pinned()]
        weather = known_weather(conn, context.clock.real.now())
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
    return round(clock.real_of(moment).timestamp() * 1000)
