"""Gifts from visitors: offered each real day to the owner and to each friend first seen
watching; once taken out of the willow's hollow, kept or put back as any find."""

import logging
from collections.abc import Callable, Collection
from datetime import date, datetime

from hearth.loop.finds import Finding
from hearth.loop.life import Life
from hearth.mail.people import KEEPER
from hearth.storage import transaction
from hearth.thinking.town.gift_ideas import IdeaMaker
from hearth.thinking.town.offering import Offerer
from hearth.town.clock import to_local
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
        offerings: Offerings | None,
        offerer: Offerer | None,
        idea_maker: IdeaMaker,
        watching: Callable[[], Collection[str]] = frozenset,
    ) -> None:
        """Without both `offerings` and `offerer` no gifts are offered; `watching` says
        who watches (nobody, by default)."""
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
        """Offer the owner the real day's gifts at its first tick: whether it did."""
        return self._offer(KEEPER, "the owner", now)

    def offer_to_a_friend(self, now: datetime) -> bool:
        """Offer a friend first seen watching today the real day's gifts, one friend
        a tick, as each may call the model; whether it did."""
        if self.offerings is None or self.offerer is None:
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
        """Offer `giver` (`whose` in the log) the real day's gifts, if not yet offered,
        made from the day's ideas or picked from the list; whether it did."""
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
        """Today's ideas for the gifts: those kept for it, else ones thought up now
        (once a real day), else the latest kept, if any."""
        kept = offerings.ideas_on(today)
        if kept is not None:
            return kept
        if self._ideas_asked_on != today:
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
        return to_local(self.life.clock.real.now()).date()

    def look_in_hollow(self, at: datetime, place: str) -> None:
        """Take out the gift waiting longest in the willow's hollow, and who left it.
        The first it ever takes out is a big moment."""
        finds = self.finding.finds
        if finds is None:
            return
        with transaction(self.life.conn):
            first = not finds.any_gifts()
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
                place,
                text,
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
                place,
                text,
                EATEN_MEMORY_STRENGTH,
                person=eaten.given_by,
            )
