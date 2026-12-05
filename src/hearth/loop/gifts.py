"""Gifts from visitors (see town.gifts and thinking.offering): the gifts offered each
real day, taking a gift out of the willow's hollow, and washing food in the stream
and eating it. Once in its paws, a gift is kept or put back (turned down) as
anything it finds is, and something to mend may go to the workshop's shelf (see
loop.finds and loop.workbench).

Taking a gift out eases its need for company a little (GIFT_COMPANY), whoever left
it, as someone thought of it; food eases its rest a little more, as the activity of
eating it says (see places.toml)."""

import logging
from datetime import date, datetime

from hearth.loop.finds import Finding
from hearth.loop.life import Life
from hearth.storage import transaction
from hearth.thinking.offering import Offerer
from hearth.town.clock import real_clock, to_local
from hearth.town.gifts import Offerings, from_whom

# How much taking a gift out eases its need for company.
GIFT_COMPANY = 0.1
# How strong the memory of taking a gift out starts, and of eating one.
GIFT_MEMORY_STRENGTH = 0.7
EATEN_MEMORY_STRENGTH = 0.6

log = logging.getLogger(__name__)


class Gifting:
    def __init__(
        self,
        life: Life,
        finding: Finding,
        offerings: Offerings | None = None,
        offerer: Offerer | None = None,
    ) -> None:
        """`finding` keeps what it finds, gifts among them; without its finds there
        is no hollow. `offerings` keeps the gifts offered each real day, and
        `offerer` makes them up or picks them; without both, nothing is offered."""
        self.life = life
        self.finding = finding
        self.offerings = offerings
        self.offerer = offerer
        # The real day the gifts were last seen to be offered for.
        self._offered_on: date | None = None

    def offer_today(self, now: datetime) -> bool:
        """Offer the gifts of the real day it is, once a day, at its first tick:
        made up, or picked from the list, none like what was offered lately (see
        offering). Returns True if it offered them now."""
        if self.offerings is None or self.offerer is None:
            return False
        today = to_local(real_clock(self.life.clock).now()).date()
        if self._offered_on == today:
            return False
        self._offered_on = today
        if self.offerings.on(today):
            return False
        avoid = self.offerings.offered_lately(today)
        offered = self.offerer.offer(avoid, self.life.rng)
        self.offerings.offer(today, offered, now)
        log.info("Today's gifts: %s.", "; ".join(gift.name for gift, _ in offered))
        return True

    def look_in_hollow(self, at: datetime, place: str) -> None:
        """Take the gift that has waited longest out of the willow's hollow, into
        its paws, with who left it, or that they did not say. The first gift it
        ever takes out is a big moment."""
        finds = self.finding.finds
        if finds is None:
            return
        with transaction(self.life.conn):
            first = not finds.gifts()
            taken = finds.take_waiting()
            if taken is None:
                return
            who = from_whom(taken.given_by, self.life.known_people())
            text = f"found {taken.text} in the willow's hollow, left by {who}"
            if taken.wrong:
                text += f": {taken.wrong}"
            self.life.memory.note(
                at,
                "noticed",
                text,
                place,
                GIFT_MEMORY_STRENGTH,
                person=taken.given_by,
                big=first,
            )
        self.life.needs.nudge({"company": -GIFT_COMPANY})

    def eat_held(self, at: datetime, place: str) -> None:
        """Wash the food it is holding in the stream, and eat it."""
        finds = self.finding.finds
        if finds is None:
            return
        with transaction(self.life.conn):
            eaten = finds.eat_held(at)
            if eaten is None:
                return
            given = self.finding.given(eaten)
            text = f"washed {eaten.name} in the stream and ate it{given}"
            self.life.memory.note(
                at,
                "noticed",
                text,
                place,
                EATEN_MEMORY_STRENGTH,
                person=eaten.given_by,
            )
