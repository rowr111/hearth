"""What the resident looks up at the old terminal in the workshop (see
remembering.lookups and thinking.looking)."""

import logging
from datetime import datetime

from hearth.loop.life import Life
from hearth.remembering.lookups import Lookups, Topic, sites, what_was_looked_up
from hearth.situation import to_look_up
from hearth.storage import transaction
from hearth.thinking.looking import Looker, LookupContext
from hearth.words import join

# How strong the memory of what it found out at the old terminal starts.
LOOKUP_MEMORY_STRENGTH = 0.6

log = logging.getLogger(__name__)


class Terminal:
    def __init__(
        self,
        life: Life,
        looker: Looker | None = None,
        lookups: Lookups | None = None,
    ) -> None:
        """`looker` looks things up on the web at the old terminal, and `lookups`
        keeps what it looked up there: without `lookups` there is nothing to look
        up, and without a looker it is not offered."""
        self.life = life
        self.looker = looker
        self.lookups = lookups

    def to_look_up(self) -> Topic | None:
        """What it could look up at the old terminal now (see to_look_up); nothing
        without a looker, so the terminal is not offered, nor noticed."""
        if self.looker is None:
            return None
        return to_look_up(
            self.lookups,
            self.life.threads,
            self.life.interests,
            self.life.clock.now(),
        )

    def look_up(self, at: datetime, place: str) -> None:
        """Look one thing up at the old terminal. What it found goes in the feed,
        with the sites it read it on, and becomes a memory, linked to the question
        it was about, if it was one. When it thinks better of it, as not suiting an
        all-ages town, only that goes in the feed, without the topic, and nothing is
        remembered. The sitting is kept either way, so it counts toward the day's
        (see lookups)."""
        if self.lookups is None:
            return
        memory, threads = self.life.memory, self.life.threads
        topic = self.lookups.next_topic(at, threads, self.life.interests)
        if topic is None:
            return
        context = LookupContext(topic, self.lookups.found_before(topic))
        found = self.looker.look_up(context) if self.looker is not None else None
        done = what_was_looked_up(topic)
        # The sitting, and what it makes of it, go in together.
        with transaction(self.life.conn):
            if found is None:
                self.lookups.record(at, topic, "hummed")
                memory.add_feed(
                    at,
                    "did",
                    "sat at the old terminal, but it only hummed and showed nothing",
                )
                return
            if found.declined:
                self.lookups.record(
                    at, topic, "declined", searches=found.searches, pages=found.pages
                )
                memory.add_feed(
                    at, "did", "sat down at the old terminal, then thought better of it"
                )
                return
            self.lookups.record(
                at,
                topic,
                "found",
                found.text,
                found.sources,
                found.searches,
                found.pages,
            )
            on = sites(found.sources)
            memory.add_feed(
                at,
                "noticed",
                f'{done}: "{found.text}"' + (f" ({join(on)})" if on else ""),
            )
            memory_id = memory.remember(
                at,
                place,
                f'{done} at the old terminal: "{found.text}"',
                LOOKUP_MEMORY_STRENGTH,
            )
            if topic.thread_id is not None and threads is not None:
                threads.link(topic.thread_id, [memory_id])
        log.info("%s.", done.capitalize())
