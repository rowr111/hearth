"""Looking things up at the old terminal in the workshop."""

import logging
from datetime import datetime

from hearth.loop.life import Life
from hearth.remembering.lookups import Lookups, sites, what_was_looked_up
from hearth.storage import transaction
from hearth.thinking.looking import Looker, LookupContext
from hearth.words import join

# How strong the memory of what it found out at the old terminal starts.
LOOKUP_MEMORY_STRENGTH = 0.6

log = logging.getLogger(__name__)


class Terminal:
    def __init__(self, life: Life, looker: Looker, lookups: Lookups) -> None:
        """`looker` looks things up on the web, and `lookups` keeps what it found."""
        self.life = life
        self.looker = looker
        self.lookups = lookups

    def look_up(self, at: datetime, place: str) -> None:
        """Look one thing up: what it found goes in the feed, with its sites, and in
        memory, linked to its question if any. Thinking better of it (not for an
        all-ages town) puts only that in the feed. Either way the sitting counts
        toward the day's."""
        memory, threads = self.life.memory, self.life.threads
        topic = self.lookups.next_topic(at, threads, self.life.interests)
        if topic is None:
            return
        context = LookupContext(topic, self.lookups.found_before(topic))
        found = self.looker.look_up(context)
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
