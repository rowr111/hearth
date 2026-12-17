"""Making up tunes at the workshop's keyboard: new or reworked, kept, and put in the
jukebox if it chooses."""

import logging
from datetime import datetime

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life, PutUpWords
from hearth.loop.making import Maker
from hearth.making.tunes import TuneError, read_tune, revised
from hearth.making.works import MUSIC, Occasion, Work, WorkError, Works
from hearth.storage import transaction
from hearth.thinking.answers import by_number
from hearth.thinking.composing import Composer, ListenContext, TuneContext
from hearth.thinking.workshop import LookedBack

# How strongly making up a tune is remembered; tunes shown at the keyboard besides
# the last; and tunes of its own offered to rework.
TUNE_MEMORY_STRENGTH = 0.6
TUNES_SHOWN = 8
TUNES_OFFERED = 3
# How the feed says a tune was put in the jukebox.
PUT_IN = PutUpWords(
    up='put "{title}" in the jukebox',
    swapped='took "{down}" out of the jukebox, to the record crate, and put '
    '"{title}" in its place',
)

log = logging.getLogger(__name__)


class Keyboard(Maker):
    craft = MUSIC

    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        works: Works | None = None,
        composer: Composer | None = None,
    ) -> None:
        """`composer` makes up tunes, kept in `works`; without both, it is not offered
        the keyboard."""
        super().__init__(life, crafting, works)
        self.composer = composer

    def can_play(self) -> bool:
        """Whether it has it in it to make up a tune now: a composer, and the allowance
        allowing it; whether it may make up more today is its works' to say."""
        return self.composer is not None and self.composer.can_play()

    def make(self, at: datetime, place: str, doing: str) -> list[str]:
        """Make up a tune, or rework one offered, then go back over it and mend it if
        it likes. Kept unless its title was used lately, remembered, and put in the
        jukebox if it chose so, a reworking taking its tune's place."""
        works, composer = self.works, self.composer
        if works is None or composer is None:
            return []
        memory = self.life.memory
        recent = works.tunes(TUNES_SHOWN + 1)
        may = works.to_rework()
        offered = sorted(
            self.life.rng.sample(may, min(TUNES_OFFERED, len(may))),
            key=lambda work: (work.made_at, work.id),
            reverse=True,
        )
        context = TuneContext(
            self._at_work(at, place, doing),
            last=recent[0] if recent else None,
            earlier=recent[1:],
            to_rework=offered,
        )
        # The go counts toward the day's, whatever comes of it, as it costs.
        works.went(MUSIC, at)
        made = composer.compose(context)
        if made is None:
            memory.add_feed(at, "did", "sat at the keyboard but nothing came")
            return []
        try:
            tune, unread = read_tune(made.text)
        except TuneError as error:
            log.info("Nothing kept from the keyboard: %s", error)
            memory.add_feed(at, "did", "sat at the keyboard but nothing came")
            return []
        if unread:
            log.info("%d lines of a tune could not be played.", len(unread))
        reworks = by_number(made.rework, offered)
        if reworks is None and made.rework:
            log.info("It reworked tune %d, not one offered: kept as new.", made.rework)
        title = made.title
        listened = composer.listen(
            ListenContext(
                made, tune, unread, tune.describe(), reworks, works.shown(MUSIC)
            )
        )
        if listened is not None:
            title = listened.title or title
            if listened.mends:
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
                    Occasion(at, place, self.life.interest_named(at, made.about)),
                    reworks,
                )
                memory.note(
                    at,
                    "did",
                    place,
                    f"{'reworked' if reworks else 'made up'} {work.form}, "
                    f'"{work.title}"',
                    TUNE_MEMORY_STRENGTH,
                )
                if listened is not None and listened.show:
                    self.life.put_up(works, work, listened.take_down, at, PUT_IN)
        except WorkError as error:
            log.info("Nothing kept from the keyboard: %s", error)
            memory.add_feed(
                at, "did", "made up a tune at the keyboard, but did not keep it"
            )
            return []
        log.info(
            "%s %s, %d seconds long.",
            "Reworked" if reworks else "Made up",
            work.form,
            round(tune.seconds),
        )
        return _note_lines(work, reworks, listened)


def _note_lines(
    work: Work, reworks: Work | None, listened: LookedBack | None
) -> list[str]:
    """What it just made up, as the note on the go is told it: its form and title,
    the tune it reworked, if any, and what it made of it, going back over it."""
    if reworks is not None:
        lines = [
            (
                f'What you just reworked, {work.form} called "{work.title}", '
                f'from your tune "{reworks.title}".'
            )
        ]
    else:
        lines = [f'What you just made up, {work.form} called "{work.title}".']
    if listened is not None and listened.impression:
        lines.append(f"What you made of it, going back over it: {listened.impression}")
    return lines
