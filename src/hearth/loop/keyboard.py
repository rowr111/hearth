"""Making up tunes at the workshop's keyboard (see making.tunes and
thinking.composing): what it makes up, or reworks of its own, goes back over and
mends, kept as a tune, or as a new version of the tune it reworked, and put in the
gallery's jukebox if it chooses."""

import logging
from datetime import datetime

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life, PutUpWords
from hearth.making.tunes import TuneError, describe, read_tune, revised
from hearth.making.works import MUSIC, Work, WorkError, Works
from hearth.storage import transaction
from hearth.thinking.composing import Composer, ListenContext, TuneContext
from hearth.town.clock import real_time

# How strong the memory of making up a tune of its own starts; how many of its
# tunes before the last it is shown at the keyboard, by title and form; and how
# many of its own it is offered to go back to and rework, at random among those it
# may (see making.works' to_rework).
TUNE_MEMORY_STRENGTH = 0.6
TUNES_SHOWN = 8
TUNES_OFFERED = 3
# How the feed says a tune was put in the gallery's jukebox: in the first place
# free, or, every place full, in place of the one it chose, whose tune goes to the
# record crate (see Life.put_up).
PUT_IN = PutUpWords(
    up='put "{title}" in the jukebox',
    swapped='took "{down}" out of the jukebox, to the record crate, and put '
    '"{title}" in its place',
)

log = logging.getLogger(__name__)


class Keyboard:
    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        works: Works | None = None,
        composer: Composer | None = None,
    ) -> None:
        """`composer` makes up tunes at the workshop's keyboard, kept in `works`;
        without both, it is not offered the keyboard. `crafting` has its notes on
        its crafts."""
        self.life = life
        self.crafting = crafting
        self.works = works
        self.composer = composer
        # What it made up just now, if anything, for the note on the go at music
        # that follows (see the crafts' practice_go), and the tune it reworked, if
        # it reworked one.
        self.made: Work | None = None
        self.reworked: Work | None = None
        # What it made of what it made up just now, going back over it, if
        # anything, for the note on the go at music that follows.
        self.listened: str | None = None

    def room_to_play(self, now: datetime) -> bool:
        """Whether it may make up a tune now (see making.tunes)."""
        clock = self.life.clock
        return (
            self.works is not None
            and self.composer is not None
            and self.works.room_to_play(now, lambda moment: real_time(clock, moment))
            and self.composer.can_play()
        )

    def play(self, at: datetime, place: str, doing: str) -> None:
        """Make up a tune of its own at the keyboard (see making.tunes and
        thinking.composing), from its day and its own earlier tunes, or rework one
        of those it is offered, then go back over it, and mend it if it likes. It
        is kept if its title is not one used lately (see making.works), a reworking
        as a new version of its tune, and goes in its memory as it is kept, and in
        the gallery's jukebox if it chose so, going back over it (see PUT_IN); a
        reworking of a tune in the jukebox takes its place there. `doing` is how
        the sitting reads ("making up a tune at the old keyboard")."""
        self.made = None
        self.reworked = None
        self.listened = None
        works, composer = self.works, self.composer
        if works is None or composer is None:
            return
        memory = self.life.memory
        today = self.life.feed_today(at)
        recent = works.tunes(TUNES_SHOWN + 1)
        may = works.to_rework()
        offered = sorted(
            self.life.rng.sample(may, min(TUNES_OFFERED, len(may))),
            key=lambda work: (work.made_at, work.id),
            reverse=True,
        )
        context = TuneContext(
            now=at,
            feelings=self.life.needs.describe(),
            doing=doing,
            today=today,
            # What it noticed today, and where it is, bring up what it knows;
            # anyone may hear what it plays, so nothing tied to a person.
            known=self.life.known_in_public(today, place, at),
            interests=self.life.described_interests(at),
            threads=self.life.described_threads(),
            practice_notes=self.crafting.earlier_notes("music"),
            last=recent[0] if recent else None,
            earlier=recent[1:],
            to_rework=offered,
        )
        # The go counts toward the day's, whatever comes of it, as it costs.
        works.went(MUSIC, at)
        made = composer.compose(context)
        if made is None:
            memory.add_feed(at, "did", "sat at the keyboard but nothing came")
            return
        try:
            tune, unread = read_tune(made.text)
        except TuneError as error:
            log.info("Nothing kept from the keyboard: %s", error)
            memory.add_feed(at, "did", "sat at the keyboard but nothing came")
            return
        if unread:
            log.info("%d lines of a tune could not be played.", len(unread))
        reworks = None
        if 1 <= made.rework <= len(offered):
            reworks = offered[made.rework - 1]
        elif made.rework:
            log.info("It reworked tune %d, not one offered: kept as new.", made.rework)
        title = made.title
        listened = composer.listen(
            ListenContext(
                made, tune, unread, describe(tune), reworks, works.shown(MUSIC)
            )
        )
        if listened is not None:
            self.listened = listened.impression or None
            title = listened.title or title
            if listened.changes or listened.add.strip():
                try:
                    tune, unread = revised(tune, listened.changes, listened.add)
                    if unread:
                        log.info(
                            "%d lines it changed or added could not be played.",
                            len(unread),
                        )
                except TuneError as error:
                    log.info("Its tune was left as it was: %s", error)
        try:
            with transaction(self.life.conn):
                work = works.tune(
                    made.form,
                    title,
                    tune.text(),
                    at,
                    place,
                    reworks,
                    interest=self.life.interest_named(at, made.about),
                )
                memory.note(
                    at,
                    "did",
                    f"{'reworked' if reworks else 'made up'} {work.form}, "
                    f'"{work.title}"',
                    place,
                    TUNE_MEMORY_STRENGTH,
                )
                if listened is not None and listened.jukebox:
                    self.life.put_up(works, work, listened.take_out, at, PUT_IN)
        except WorkError as error:
            log.info("Nothing kept from the keyboard: %s", error)
            self.listened = None
            memory.add_feed(
                at, "did", "made up a tune at the keyboard, but did not keep it"
            )
            return
        self.made = work
        self.reworked = reworks
        log.info(
            "%s %s, %d seconds long.",
            "Reworked" if reworks else "Made up",
            work.form,
            round(tune.seconds),
        )

    def made_lines(self) -> list[str]:
        """What it made up just now, if anything, as the note on the go is told it:
        by its form and title, what it reworked, if it reworked one of its tunes,
        and what it made of it, going back over it."""
        work = self.made
        if work is None:
            return []
        if self.reworked is not None:
            lines = [
                (
                    f'What you just reworked, {work.form} called "{work.title}", '
                    f'from your tune "{self.reworked.title}".'
                )
            ]
        else:
            lines = [f'What you just made up, {work.form} called "{work.title}".']
        if self.listened:
            lines.append(f"What you made of it, going back over it: {self.listened}")
        return lines
