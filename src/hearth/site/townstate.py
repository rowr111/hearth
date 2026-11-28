"""What the Town page is told every second or so: where the resident is and what it
is doing, in plain words, whether it is asleep, and whether mail is waiting.

It is read from what the loop saved and from the database, read-only, so watching
never affects the resident. While it walks, the walk's start and end are given in
real time (milliseconds since 1970, as the browser counts), so the page can move it
smoothly along the way between one asking and the next.
"""

from datetime import datetime
from typing import Any

from hearth.loop import load_state
from hearth.mail.letters import Letters
from hearth.site.pages import PageContext, connect_read_only
from hearth.town.clock import Clock, real_time
from hearth.town.moves import Activity, Go


def town_state(context: PageContext) -> dict[str, Any]:
    """The resident's state as the Town page draws it: `place` is where it is (the
    place it set out from, while it walks), `doing` says what it is doing, `walk`
    is the walk under way, if any, with its start and end in real time, and `mail`
    says whether mail is waiting."""
    conn = connect_read_only(context.database)
    try:
        world_state, _ = load_state(conn, context.town)
        mail = bool(Letters(conn).unread())
    finally:
        conn.close()
    name = context.resident.name
    if world_state is None:
        return {
            "place": context.town.start,
            "doing": f"{name} is just waking up.",
            "asleep": False,
            "walk": None,
            "mail": mail,
        }
    underway = world_state.underway
    move = underway.move if underway is not None else None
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
        "mail": mail,
    }


def _real_ms(clock: Clock, moment: datetime) -> int:
    """A town moment as the real moment it was or will be, in milliseconds."""
    return round(real_time(clock, moment).timestamp() * 1000)
