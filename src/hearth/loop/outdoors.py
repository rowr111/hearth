"""What comes to the resident from outside its choosing: the weather, which it hears,
which may wet it outdoors and wake it on a wild night; the small things that happen
to it now and then (see happenings); and the town's chores running out (see
chores)."""

import logging
from datetime import datetime

from hearth.loop.life import Life
from hearth.storage import load_state_value, save_state, transaction
from hearth.thinking.happener import Happener, HappeningContext
from hearth.town.chores import Chores
from hearth.town.clock import clock_text, part_of_day, real_clock, to_local
from hearth.town.happenings import REPEAT_WITHIN, next_moment
from hearth.town.moves import Activity, Move
from hearth.town.weather import (
    TURNS,
    WETTED,
    WOKEN,
    Weather,
    WeatherSource,
    outdoor_rises,
    still_counts,
    weather_to_json,
)

# A wild night (a storm, or a strong wind) wakes it once: this much less rested, and
# a memory this strong. Getting wet outdoors makes a memory this strong.
WOKEN_REST = 0.15
WOKEN_MEMORY_STRENGTH = 0.6
WET_MEMORY_STRENGTH = 0.5

# How strong the memory of a chore running out starts, such as the lamp going out.
CHORE_MEMORY_STRENGTH = 0.5

log = logging.getLogger(__name__)


class Outdoors:
    def __init__(
        self,
        life: Life,
        weather: WeatherSource | None = None,
        happener: Happener | None = None,
        chores: Chores | None = None,
    ) -> None:
        """`weather` is where the real weather comes from, if anywhere. `happener`
        makes up or picks the small things that happen to it now and then, if
        anything does, and `chores` how the town's chores stand."""
        self.life = life
        self.weather_source = weather
        # The weather heard before a restart, while it still counts, so the first
        # weather heard is compared with it to tell whether the weather has turned.
        self.weather: Weather | None = (
            still_counts(weather.known, real_clock(life.clock).now())
            if weather is not None
            else None
        )
        # When the sleep it was last woken from began, so a wild night wakes it once.
        self._woken_from: datetime | None = None
        self.happener = happener
        # When the next happening comes (a random moment, see next_moment), and the
        # happenings of the last few days, which none may be like, kept so a
        # restart neither brings the next one early nor repeats one.
        saved_happenings = load_state_value(life.conn, "happenings") or {}
        upcoming = saved_happenings.get("next")
        self.next_happening = datetime.fromisoformat(upcoming) if upcoming else None
        self.recent_happenings = [
            (datetime.fromisoformat(at), text)
            for at, text in saved_happenings.get("recent", [])
        ]
        self.chores = chores
        if chores is not None:
            chores.start(life.clock.now())

    def saved(self) -> dict[str, object] | None:
        """The happenings as they are saved, once the next one is set (see save)."""
        if self.next_happening is None:
            return None
        recent = [[at.isoformat(), text] for at, text in self.recent_happenings]
        return {"next": self.next_happening.isoformat(), "recent": recent}

    # --- Weather --------------------------------------------------------------------

    def check_weather(self, now: datetime) -> bool:
        """Hear the weather when it is due, and note in the feed when it turns.
        Returns True if anything changed."""
        if self.weather_source is None:
            return False
        before, heard = self.weather, self.weather_source.known
        self.weather = self.weather_source.current(now)
        known = self.weather_source.known
        turned = (
            before is not None
            and self.weather is not None
            and self.weather.kind != before.kind
        )
        # What was heard, and the feed's line if it turned, go in together.
        with transaction(self.life.conn):
            if known is not None and known is not heard:
                save_state(self.life.conn, "weather", weather_to_json(known), now)
            if turned:
                # The weather keeps real time, but what happens to the resident keeps
                # the town's.
                self.life.memory.add_feed(
                    self.life.clock.now(), "noticed", TURNS[self.weather.kind]
                )
        return turned or known is not heard

    def rises(self, place: str) -> dict[str, float]:
        """How much faster needs rise, per hour, at a place in this weather."""
        at = self.life.world.town.places.get(place)
        if at is None or not at.outdoors:
            return {}
        return dict(outdoor_rises(self.weather))

    def get_wet(self, at: datetime, place: str) -> None:
        """Arriving outdoors in rain, snow or a storm wets it, and it remembers."""
        outside = self.life.world.town.places.get(place)
        if outside is None or not outside.outdoors:
            return
        if self.weather is None or not self.weather.wet:
            return
        text = f"{WETTED[self.weather.kind]} {outside.where}"
        self.life.memory.note(at, "noticed", text, place, WET_MEMORY_STRENGTH)

    def wake_in_a_wild_night(self, now: datetime) -> bool:
        """A storm or a strong wind wakes it once a sleep, leaving it less rested.
        Returns True if it woke."""
        underway = self.life.world.state.underway
        asleep = (
            underway is not None
            and isinstance(underway.move, Activity)
            and underway.move.sleep
        )
        if not asleep or self.weather is None or not self.weather.wild:
            return False
        if self._woken_from == underway.started_at:
            return False
        self._woken_from = underway.started_at
        text = WOKEN["storm" if self.weather.kind == "storm" else "wind"]
        self.life.advance_needs(self.life.needs, now, underway.move)
        self.life.needs.nudge({"rest": WOKEN_REST})
        self.life.memory.note(
            now,
            "noticed",
            text,
            self.life.world.state.location,
            WOKEN_MEMORY_STRENGTH,
        )
        return True

    # --- Happenings and chores -----------------------------------------------------

    def happen(self, now: datetime) -> bool:
        """Now and then, at a random moment, something small happens that it cannot
        control (see happenings). Returns True if the next moment was set, or
        something happened."""
        if self.happener is None:
            return False
        if self.next_happening is None:
            self.next_happening = next_moment(now, self.life.rng)
            return True
        if now < self.next_happening:
            return False
        self.next_happening = next_moment(now, self.life.rng)
        self.recent_happenings = [
            (at, text)
            for at, text in self.recent_happenings
            if now - at < REPEAT_WITHIN
        ]
        underway = self.life.world.state.underway
        move = underway.move if underway is not None else None
        asleep = isinstance(move, Activity) and move.sleep
        place = self.life.world.state.location
        context = self._happening_context(now, place, move, asleep)
        happening = self.happener.happen(context, self.life.rng)
        if happening is None:
            return True
        self.life.advance_needs(self.life.needs, now, move, self.rises(place))
        self.life.needs.nudge(happening.changes)
        with transaction(self.life.conn):
            self.life.memory.add_feed(now, "noticed", happening.text)
            if happening.memory is not None:
                self.life.memory.remember(now, place, happening.text, happening.memory)
        self.recent_happenings.append((now, happening.text))
        log.info("Happened: %s.", happening.text)
        return True

    def _happening_context(
        self, now: datetime, key: str, move: Move | None, asleep: bool
    ) -> HappeningContext:
        """Where it is and how things stand, for what happens now."""
        place = self.life.world.town.places[key]
        local = to_local(now)
        part = part_of_day(local)
        weather = self.life.world.weather
        return HappeningContext(
            place=key,
            place_name=place.name,
            description=place.description,
            things=tuple(place.things),
            part=part,
            time=clock_text(local),
            weather=weather.describe(daylight=part != "night") if weather else "",
            asleep=asleep,
            doing=move.doing if move is not None and not asleep else "",
            recent=tuple(text for _, text in self.recent_happenings),
        )

    def chore_states(self) -> dict[str, str]:
        return self.chores.states(self.life.clock.now()) if self.chores else {}

    def note_chores_run_out(self, now: datetime) -> bool:
        """Put each chore that has just run out in the feed, once, and remember it, all
        at once. Returns True if any had."""
        if self.chores is None:
            return False
        with transaction(self.life.conn):
            out = self.chores.newly_out(now)
            for chore in out:
                self.life.memory.note(
                    now,
                    "noticed",
                    chore.out,
                    self.life.world.state.location,
                    CHORE_MEMORY_STRENGTH,
                )
        return bool(out)
