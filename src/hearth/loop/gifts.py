"""Gifts from visitors (see town.gifts and thinking.offering): the gifts offered each
real day, to the owner and to each friend who visits, taking a gift out of the
willow's hollow, and washing food in the stream and eating it. Once in its paws, a
gift is kept or put back (turned down) as anything it finds is, and something to
mend may go to the workshop's shelf (see loop.finds and loop.workbench).

The owner's gifts are offered at the real day's first tick. A friend's are offered
the first time hearth sees them watching at the front door that day (see
Sender.watching), one friend a tick at most, as each may be a call to the model;
until then, they are offered the last they had. Each set is made with the day's
ideas (see thinking.gift_ideas), which the big model thinks up once a real day,
before the day's first set: if it cannot, the latest ideas kept are used. They are
kept in a random order, and each set that day is dealt the next share of them, in
turn (see GiftIdeas.dealt).

Taking a gift out eases its need for company a little (GIFT_COMPANY), whoever left
it, as someone thought of it; food eases its rest a little more, as the activity of
eating it says (see places.toml)."""

import logging
from collections.abc import Callable, Collection
from datetime import date, datetime

from hearth.loop.finds import Finding
from hearth.loop.life import Life
from hearth.mail.people import KEEPER
from hearth.storage import transaction
from hearth.thinking.gift_ideas import IdeaMaker
from hearth.thinking.offering import Offerer
from hearth.town.clock import real_clock, to_local
from hearth.town.gifts import GiftIdeas, Offerings, from_whom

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
        idea_maker: IdeaMaker | None = None,
        watching: Callable[[], Collection[str]] | None = None,
    ) -> None:
        """`finding` keeps what it finds, gifts among them; without its finds there
        is no hollow. `offerings` keeps the gifts offered each real day, and
        `offerer` makes them up or picks them; without both, nothing is offered.
        `idea_maker` thinks up the day's ideas they are made with; without it, the
        latest kept are used, if any. `watching` says who is watching at the front
        door now (the owner, as hearth names them, and friends, by id); without it,
        only the owner is offered gifts."""
        self.life = life
        self.finding = finding
        self.offerings = offerings
        self.offerer = offerer
        self.idea_maker = idea_maker
        self.watching = watching
        # The real day each giver's gifts were last seen to be offered for, by
        # their internal key; and the real day the day's ideas were last asked for.
        self._offered_on: dict[str, date] = {}
        self._ideas_asked_on: date | None = None

    def offer_today(self, now: datetime) -> bool:
        """Offer the owner the gifts of the real day it is, once a day, at its first
        tick (see _offer). Returns True if it offered them now."""
        return self._offer(KEEPER, "the owner", now)

    def offer_to_a_friend(self, now: datetime) -> bool:
        """Offer the gifts of the real day it is to a friend watching at the front
        door whose invite is not revoked, the first time they are seen watching that
        day (see _offer): one friend at most, as each may be a call to the model.
        Returns True if it offered them now."""
        if self.watching is None or self.offerings is None or self.offerer is None:
            return False
        today = self._today()
        for person in sorted(set(self.watching()) - {KEEPER}):
            if self._offered_on.get(person) == today:
                continue
            friend = self.life.people.friend(person)
            if friend is not None and self._offer(person, friend.username, now):
                return True
        return False

    def _offer(self, giver: str, whose: str, now: datetime) -> bool:
        """Offer `giver` (an internal key, `whose` in the log) the gifts of the real
        day it is, unless theirs are offered already: made up with the day's ideas
        (see _ideas), or picked from the list, none like what they were offered
        lately (see offering). Returns True if it offered them now."""
        if self.offerings is None or self.offerer is None:
            return False
        today = self._today()
        if self._offered_on.get(giver) == today:
            return False
        self._offered_on[giver] = today
        if self.offerings.on(giver, today):
            return False
        avoid = self.offerings.offered_lately(giver, today)
        ideas = self._ideas(self.offerings, today, now)
        # Each set that day is dealt the next share of the ideas, in turn.
        turn = self.offerings.givers_on(today)
        dealt = ideas.dealt(turn) if ideas is not None else None
        offered = self.offerer.offer(avoid, self.life.rng, dealt)
        self.offerings.offer(giver, today, offered, now)
        log.info(
            "Today's gifts for %s: %s.",
            whose,
            "; ".join(gift.name for gift, _ in offered),
        )
        return True

    def _ideas(
        self, offerings: Offerings, today: date, now: datetime
    ) -> GiftIdeas | None:
        """The ideas to make the gifts of the real day it is (`today`) with: those
        kept for it; or, once a real day, those the idea maker thinks up now, kept
        at `now`; or, if it cannot, the latest kept, if any."""
        kept = offerings.ideas_on(today)
        if kept is not None:
            return kept
        if self.idea_maker is not None and self._ideas_asked_on != today:
            self._ideas_asked_on = today
            ideas = self.idea_maker.ideas(today, offerings.ideas_lately(today))
            if ideas is not None:
                kept = offerings.keep_ideas(ideas.shuffled(self.life.rng), now)
                log.info(
                    "Today's gift ideas: %d examples and %d themes.",
                    sum(len(names) for names in kept.examples.values()),
                    len(kept.themes),
                )
                return kept
        return offerings.latest_ideas()

    def _today(self) -> date:
        """The real day it is, where hearth runs."""
        return to_local(real_clock(self.life.clock).now()).date()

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
