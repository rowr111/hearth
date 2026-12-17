"""The night's look back: once a day, on falling asleep or by 4 am, the resident looks
back on its day, which changes what it believes, keeps and lets fade, its lines,
threads, interests and crafts, what it has settled, and views."""

import logging
from collections.abc import Sequence
from datetime import date, datetime, timedelta

from hearth.loop.crafts import Crafting
from hearth.loop.life import Life
from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import name_of
from hearth.making.works import Works
from hearth.remembering.diary import Diary, Entry
from hearth.remembering.keys import craft_key, interest_key, place_key
from hearth.remembering.memory import BIG_STRENGTH, PERSON_STRENGTH
from hearth.resident.beliefs import Belief, Beliefs
from hearth.resident.character import Character
from hearth.resident.crafts import PracticeNote
from hearth.resident.evidence import borne_out_by
from hearth.resident.growth import Growth
from hearth.resident.interests import MAX_INTERESTS, TIRED_CAP, TIRED_DAYS, TIRED_REST
from hearth.resident.settled import Settled
from hearth.resident.views import (
    ON_MIND_DAYS,
    SAID_SHOWN,
    SUBJECTS_SHOWN,
    Subject,
    Views,
    on_its_mind,
)
from hearth.state import REFLECTION
from hearth.storage import transaction
from hearth.thinking.reflection import (
    ReflectionContext,
    ReflectionUnavailable,
    Reflector,
    Written,
    memorable,
)
from hearth.thinking.reflection_answer import OnMind, Reflection
from hearth.town.clock import day_of, reflection_day, reflection_span, to_local

# How strong the memory of coming to a new belief starts.
BELIEF_MEMORY_STRENGTH = 0.6

# How strong the memory of learning something about itself starts.
CHARACTER_MEMORY_STRENGTH = 0.6

# How many earlier days, in brief, the diary and nightly reflection are shown.
EARLIER_NIGHTS = 3

# Falling asleep within this long after the day turns at 4 am still ends the night
# before (sleep is only at night, so in practice from 4 to 5 am).
STILL_LAST_NIGHT = timedelta(hours=8)

# A look back that could not be done is tried again this long after, in town time.
TRY_REFLECTING_AGAIN_AFTER = timedelta(hours=1)

# How the feed puts opening a thread, and finishing one, by its kind; and how strong
# the memory of finishing one starts.
OPENING = {
    "project": "took on a project",
    "question": "began to wonder",
    "promise": "made a promise",
}
CLOSING = {
    "project": "finished",
    "question": "found an answer",
    "promise": "kept a promise",
}
THREAD_MEMORY_STRENGTH = 0.7

# A promise is remembered from when it is made, as strongly as a memory about
# someone, even a promise to itself: something is waiting on it.
PROMISE_MEMORY_STRENGTH = PERSON_STRENGTH

# How strong the memory of settling something it said about itself starts, and of
# forming or changing a view.
SETTLED_STRENGTH = 0.5
VIEW_STRENGTH = 0.5

log = logging.getLogger(__name__)


class Reflecting:
    def __init__(
        self,
        life: Life,
        crafting: Crafting,
        reflector: Reflector | None = None,
        beliefs: Beliefs | None = None,
        character: Character | None = None,
        diary: Diary | None = None,
        letters: Letters | None = None,
        board: Board | None = None,
        settled: Settled | None = None,
        views: Views | None = None,
        works: Works | None = None,
    ) -> None:
        """`reflector` looks back on the day, with the life's `growth`; `beliefs`,
        `character`, `settled` and `views` keep what it changes; the diary, `letters`,
        `board` and `crafting` hold its words; `works` masters its hobbies."""
        self.life = life
        self.crafting = crafting
        self.reflector = reflector
        self.beliefs = beliefs
        self.character = character
        self.diary = diary
        self.letters = letters
        self.board = board
        self.settled = settled
        self.views = views
        self.works = works
        self.reflected_day = REFLECTION.load(life.conn)
        # A day it could not look back on (the model could not be reached), and when
        # to try again; after a restart, 4 am tries it anyway.
        self._try_again: tuple[date, datetime] | None = None

    def reflect_if_due(self, now: datetime) -> bool:
        """Look back on yesterday if not yet, by 4 am at the latest; whether it did."""
        return self._reflect_once(reflection_day(now) - timedelta(days=1), now)

    def reflect_on_falling_asleep(self, now: datetime) -> bool:
        """Look back on today, on falling asleep; whether it did."""
        today = reflection_day(now)
        # Just after 4 am there is nothing yet to look back on of the new day.
        start, _ = reflection_span(today)
        due = today - timedelta(days=1) if now - start < STILL_LAST_NIGHT else today
        return self._reflect_once(due, now)

    def _reflect_once(self, due: date, now: datetime) -> bool:
        """Look back on `due` unless it has already, or a day it could not look back
        on waits to be tried again; whether it did."""
        if self.reflector is None or self.life.growth is None:
            return False
        # A day that could not be looked back on is tried again, once it is time.
        if self._try_again is not None:
            failed, after = self._try_again
            if now < after:
                return False
            due = max(due, failed)
        if self.reflected_day is not None and self.reflected_day >= due:
            return False
        if day_of(due) < 1:  # the town had not begun yet: nothing to look back on
            self.reflected_day = due
            return False
        return self._reflect(due, now)

    def _reflect(self, day: date, at: datetime) -> bool:
        """Look back on `day`, as the module docstring says; False if it could not be
        done just now."""
        reflector, growth = self.reflector, self.life.growth
        if reflector is None or growth is None:
            return False
        self.crafting.set_aside_idle(at)
        context = self._context(day, at, growth)
        try:
            reflection = reflector.reflect(context)
        except ReflectionUnavailable:
            # The day is not marked as looked back on, and nothing else of the
            # night's is done, until it can be.
            self._try_again = (day, at + TRY_REFLECTING_AGAIN_AFTER)
            log.info("Will try looking back on day %d again later.", day_of(day))
            return False
        new: list[Belief] = []
        # Everything the night changes goes in together, or none of it.
        with transaction(self.life.conn):
            kept = self._keep_memories(reflection, at)
            if reflection is not None:
                new = self._take_in(reflection, context, at)
            self._let_fade(day, at)
        # Only once it is all in is the day looked back on: if it fails partway, it
        # is tried again on a later tick.
        self._try_again = None
        self.reflected_day = day
        self._log_night(day, reflection, kept, new)
        return True

    def _context(self, day: date, at: datetime, growth: Growth) -> ReflectionContext:
        """What it has to go on, looking back on `day`, its days kept in `growth`."""
        life, crafting, memory = self.life, self.crafting, self.life.memory
        crafts, practice, know_how = (
            crafting.crafts,
            crafting.practice,
            crafting.know_how,
        )
        threads, interests, nights = life.threads, life.interests, life.nights
        entries = self._diary_entries(day)
        start, end = reflection_span(day)
        written = self._written_between(start, end)
        notes = crafts.notes_between(start, end) if crafts else []
        return ReflectionContext(
            day=day,
            diary_entries=entries,
            stats=growth.stats(),
            beliefs=self.beliefs.held() if self.beliefs else (),
            practice=practice.described(at) if practice else {},
            memories=memorable(memory.memories_between(start, end, at)),
            lines=self.character.changeable() if self.character else (),
            locked=self.character.locked_texts() if self.character else (),
            earlier_nights=(
                nights.recent(EARLIER_NIGHTS, before=day) if nights else ()
            ),
            threads=threads.open_threads() if threads else (),
            people=life.known_people(),
            crafts=self._crafts(),
            interests=interests.active(day) if interests else (),
            own_crafts=crafts.own() if crafts else (),
            asking=crafts.waiting() if crafts else None,
            places={key: place.name for key, place in life.world.town.places.items()},
            set_aside=crafts.set_aside() if crafts else (),
            know_how=(
                {
                    craft: know_how.tips(craft)
                    for craft in crafting.practiced(start, end)
                }
                if know_how
                else {}
            ),
            practice_notes=notes,
            faded=memory.faded(at),
            written=written,
            settled=self.settled.held() if self.settled else (),
            on_mind=self._on_mind(day, entries, written, notes),
            done=list(growth.time_spent(start, end)),
            year_ago=life.year_ago(day),
        )

    def _diary_entries(self, day: date) -> list[Entry]:
        """Its diary entries of `day`, which runs on past midnight to 4 am."""
        if self.diary is None:
            return []
        return [
            entry
            for calendar_day in (day, day + timedelta(days=1))
            for entry in self.diary.entries_on(calendar_day)
            if reflection_day(entry.at) == day
        ]

    def _keep_memories(self, reflection: Reflection | None, at: datetime) -> int:
        """Keep the memories recalled well enough, and those the night's reflection
        chose; how many it kept."""
        memory = self.life.memory
        kept = memory.keep_well_recalled(at)
        if reflection is not None:
            for keep in reflection.keep:
                kept += memory.keep(keep.memory_id, at, keep.words)
        return kept

    def _take_in(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> list[Belief]:
        """Take in everything a night's reflection said, each part of the resident its
        share; returns the beliefs it came to."""
        new = self._revise_beliefs(reflection, at)
        self._revise_character(reflection, context, at)
        self._revise_threads(reflection, context, at)
        self._revise_interests(reflection, context, at)
        self.crafting.ask(reflection, context, at)
        self.crafting.take_up(reflection, at)
        self.crafting.revise_know_how(reflection, context, at)
        self._settle(reflection, context, at)
        self._revise_views(reflection, context, at)
        for half in reflection.half_remembered:
            self.life.memory.half_remember(half.memory_id, half.words)
        self._remember_night(context.day, reflection, at)
        return new

    def _let_fade(self, day: date, at: datetime) -> None:
        """What nothing has borne out, fed or thought of for too long fades, once the
        night has taken in what the day did; and hobbies are mastered."""
        self._let_lines_fade(at)
        self._let_threads_drift(at)
        self._let_interests_fade(day, at)
        self._master_interests(day, at)
        self._hold_and_fade_views(day, at)

    def _log_night(
        self,
        day: date,
        reflection: Reflection | None,
        kept: int,
        new: Sequence[Belief],
    ) -> None:
        """Log how the look back on `day` went."""
        if reflection is None:
            log.info(
                "Reflected on day %d; beliefs left as they were; %d memories kept.",
                day_of(day),
                kept,
            )
            return
        threads, interests = self.life.threads, self.life.interests
        log.info(
            "Reflected on day %d: %d beliefs held, %d new; %d memories kept; %d lines "
            "of its own; %d threads open; %d interests.",
            day_of(day),
            len(self.beliefs.held()) if self.beliefs else 0,
            len(new),
            kept,
            len(self.character.own_lines()) if self.character else 0,
            len(threads.open_threads()) if threads else 0,
            len(interests.active(day)) if interests else 0,
        )

    def _revise_beliefs(self, reflection: Reflection, at: datetime) -> list[Belief]:
        """Take in the beliefs a night's reflection held, unless it left them as they
        were; the new ones, each remembered."""
        if self.beliefs is None or reflection.beliefs is None:
            return []
        new = self.beliefs.replace(reflection.beliefs, at)
        for belief in new:
            text = f'came to believe: "{belief.text}"'
            self.life.memory.note(
                at, "noticed", self.life.place, text, BELIEF_MEMORY_STRENGTH
            )
        return new

    def _revise_interests(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the interests a night's reflection said the day fed, or let go,
        each feed an activity made with how that activity left its mood."""
        interests, growth = self.life.interests, self.life.growth
        if interests is None:
            return
        start, end = reflection_span(context.day)
        changes = interests.revise(
            reflection.interests,
            reflection.let_go_interests,
            context.day_texts(),
            context.day,
            at,
            cap=self._interest_cap(context.day),
            lifts=growth.lifts(start, end) if growth else {},
        )
        told = [
            f'caught a spark of interest in "{interest.name}"'
            if interest.stage == "spark"
            else f'became curious about "{interest.name}"'
            for interest in changes.new
        ]
        told += [f'became curious about "{i.name}"' for i in changes.caught]
        told += [f'"{interest.name}" became a hobby' for interest in changes.hobbies]
        told += [
            f'found that "{i.name}" no longer lifts it' for i in changes.unfulfilling
        ]
        told += [f'lost interest in "{interest.name}"' for interest in changes.let_go]
        for text in told:
            self.life.memory.add_feed(at, "noticed", text)

    def _let_interests_fade(self, day: date, at: datetime) -> None:
        """Let go of the interests nothing has fed for too long, put out the sparks
        nothing fed again, and after days of being tired, set the weakest fading."""
        interests = self.life.interests
        if interests is None:
            return
        fadings = interests.fade(day, at)
        told = [f'lost interest in "{interest.name}"' for interest in fadings.dropped]
        told += [f'the spark of "{i.name}" went out' for i in fadings.went_out]
        cap = self._interest_cap(day)
        if cap < MAX_INTERESTS:
            told += [
                f'"{interest.name}" is fading: too tired to keep it up'
                for interest in interests.hold_to(cap, day)
            ]
        for text in told:
            self.life.memory.add_feed(at, "noticed", text)

    def _master_interests(self, day: date, at: datetime) -> None:
        """Master the hobbies with enough of what it made about them gone out into
        the world, each a big memory."""
        interests, works = self.life.interests, self.works
        if interests is None or works is None:
            return
        place = self.life.place
        for interest in interests.master(day, at, works.gone_out_about):
            self.life.memory.note(
                at,
                "noticed",
                place,
                f'mastered "{interest.name}"',
                BIG_STRENGTH,
                big=True,
            )

    def _interest_cap(self, day: date) -> int:
        """How many interests it can keep up: TIRED_CAP after TIRED_DAYS days running
        of being quite tired (the rest need, on average), otherwise all it holds."""
        growth = self.life.growth
        if growth is None:
            return MAX_INTERESTS
        for back in range(TIRED_DAYS):
            start, end = reflection_span(day - timedelta(days=back))
            rest = growth.mean_need("rest", start, end)
            if rest is None or rest < TIRED_REST:
                return MAX_INTERESTS
        return TIRED_CAP

    def _revise_threads(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the threads a night's reflection opened, moved on or closed."""
        threads, remembering = self.life.threads, self.life.memory
        if threads is None:
            return
        place = self.life.place
        changes = threads.revise(reflection.threads, context.day_texts(), at)
        for thread in changes.opened:
            text = f'{OPENING[thread.kind]}: "{thread.text}"'
            remembering.add_feed(at, "noticed", text)
            if thread.kind == "promise":
                remembering.remember(
                    at,
                    place,
                    text,
                    PROMISE_MEMORY_STRENGTH,
                    person=thread.person,
                )
        for thread in changes.done:
            text = f'{CLOSING[thread.kind]}: "{thread.text}"'
            remembering.note(
                at,
                "noticed",
                place,
                text,
                THREAD_MEMORY_STRENGTH,
                person=thread.person,
                big=thread.kind == "project",  # a finished project is a big moment
            )
        for thread in changes.given_up:
            remembering.add_feed(at, "noticed", f'gave up on: "{thread.text}"')
        # Moving a thread on brings back the memories linked to it on earlier
        # nights; then the day's memories it quoted are linked to it too.
        for thread in (*changes.moved, *changes.done):
            remembering.bring_back(threads.memories_of(thread.id), at)
        for thread in (*changes.opened, *changes.moved, *changes.done):
            quoted = [
                memory.id
                for memory in context.memories
                if borne_out_by(thread.evidence, [memory.text])
            ]
            threads.link(thread.id, quoted)

    def _let_threads_drift(self, at: datetime) -> None:
        """Let drift closed the threads left untouched for too long."""
        if self.life.threads is None:
            return
        for thread in self.life.threads.drift(at):
            log.info(
                'A thread drifted away, last moved on %s: "%s"',
                to_local(thread.moved_at).date(),
                thread.text,
            )

    def _crafts(self) -> list[str]:
        """The crafts it can practice somewhere in town, its own among them."""
        world = self.life.world
        return sorted(
            {
                activity.skill
                for place in world.town.places.values()
                for activity in world.activities_in(place)
                if activity.skill
            }
        )

    def _revise_character(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the lines about itself that a night's reflection gave or let go."""
        if self.character is None:
            return
        revision = self.character.revise(
            reflection.character, reflection.let_go, context.day_texts(), at
        )
        place = self.life.place
        for line in revision.added:
            text = f'learned about itself: "{line.text}"'
            self.life.memory.note(at, "noticed", place, text, CHARACTER_MEMORY_STRENGTH)
        for line in revision.let_go:
            text = f'changed its mind about itself: "{line.text}"'
            self.life.memory.add_feed(at, "noticed", text)

    def _remember_night(self, day: date, reflection: Reflection, at: datetime) -> None:
        """Keep the day summed up and the notes for tomorrow, which replace the last
        night's notes; new notes show in the feed."""
        nights = self.life.nights
        if nights is None:
            return
        earlier = nights.latest()
        nights.record(day, at, reflection.summary or "", reflection.notes)
        if reflection.summary:
            log.info("Summed up day %d: %s", day_of(day), reflection.summary)
        carried = set(earlier.notes) if earlier else set()
        for note in reflection.notes:
            if note not in carried:
                self.life.memory.add_feed(
                    at, "noticed", f'left itself a note: "{note}"'
                )

    def _let_lines_fade(self, at: datetime) -> None:
        """Let fade the lines of its own that nothing has borne out for too long."""
        if self.character is None:
            return
        for line in self.character.drop_unsupported(at):
            log.info(
                'A line of its own faded, last borne out on %s: "%s"',
                to_local(line.borne_out_at).date(),
                line.text,
            )

    def _settle(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in what a night's reflection settled about itself."""
        if self.settled is None:
            return
        changes = self.settled.revise(reflection.settled, context.own_words(), at)
        said = [f'settled something about itself: "{s.text}"' for s in changes.added]
        said += [
            f'changed what it says about {new.about}: "{new.text}"'
            for _, new in changes.replaced
        ]
        for text in said:
            self.life.memory.note(
                at, "noticed", self.life.place, text, SETTLED_STRENGTH
            )

    def _written_between(self, start: datetime, end: datetime) -> list[Written]:
        """What it wrote from `start` until `end` besides its diary: its replies and
        its pins, oldest first."""
        written = []
        if self.letters is not None:
            known = self.life.known_people()
            written += [
                Written(
                    letter.at,
                    f"your reply to {name_of(letter.person, known)}",
                    letter.text,
                )
                for letter in self.letters.written_between(start, end)
            ]
        if self.board is not None:
            written += [
                Written(pin.at, f"the {pin.kind} you pinned", pin.text)
                for pin in self.board.pinned_between(start, end)
            ]
        return sorted(written, key=lambda piece: piece.at)

    # --- Views ----------------------------------------------------------------------

    def _subjects(self, day: date) -> list[Subject]:
        """What a view can be about: the town's places, the crafts it has practiced
        or holds as its own, and what it is into."""
        world, practice = self.life.world, self.crafting.practice
        subjects = [
            Subject(
                place_key(key),
                "place",
                place.name,
                tuple(activity.label for activity in world.activities_in(place)),
            )
            for key, place in world.town.places.items()
        ]
        crafts = set(practice.standings()) if practice else set()
        if self.crafting.crafts is not None:
            crafts |= {craft.name for craft in self.crafting.crafts.own()}
        subjects += [
            Subject(craft_key(craft), "craft", craft) for craft in sorted(crafts)
        ]
        if self.life.interests is not None:
            subjects += [
                Subject(interest_key(interest.id), "interest", interest.name)
                for interest in self.life.interests.active(day)
            ]
        return subjects

    def _on_mind(
        self,
        day: date,
        entries: Sequence[Entry],
        written: Sequence[Written],
        notes: Sequence[PracticeNote],
    ) -> list[OnMind]:
        """Note what was on its mind today, from its own words; gather what it may form
        or change a view of: on its mind lately, on enough days or with a view held."""
        if self.views is None:
            return []
        subjects = self._subjects(day)
        texts = [entry.text for entry in entries] + [piece.text for piece in written]
        noted = [(note.craft, note.text) for note in notes]
        self.views.note_on_mind(day, on_its_mind(subjects, texts, noted))
        lately = self.views.lately(day)
        held = {view.subject: view for view in self.views.current()}
        found = []
        for subject in subjects:
            said, view = lately.get(subject.key), held.get(subject.key)
            if not said or (view is None and len(said) < ON_MIND_DAYS):
                continue
            found.append(
                OnMind(
                    subject.key,
                    subject.kind,
                    subject.name,
                    said[:SAID_SHOWN],
                    f'{view.firmly(day)}: "{view.text}"' if view else None,
                    subject.activities,
                )
            )
        return found[:SUBJECTS_SHOWN]

    def _revise_views(
        self, reflection: Reflection, context: ReflectionContext, at: datetime
    ) -> None:
        """Take in the views a night's reflection formed or changed."""
        if self.views is None:
            return
        said = {
            item.subject: [text for _, text in item.said] for item in context.on_mind
        }
        names = {item.subject: item.name for item in context.on_mind}
        changes = self.views.revise(reflection.views, said, names, context.day, at)
        told = [
            f'came to think of {view.name}: "{view.text}"' for view in changes.formed
        ]
        told += [
            f'changed its mind about {new.name}: "{new.text}"'
            for _, new in changes.changed
        ]
        for text in told:
            self.life.memory.note(at, "noticed", self.life.place, text, VIEW_STRENGTH)

    def _hold_and_fade_views(self, day: date, at: datetime) -> None:
        """Its views of what was on its mind today hold up, and those left unthought
        too long lapse."""
        if self.views is None:
            return
        self.views.hold(day)
        for view in self.views.fade(day, at):
            text = f"let go of what it thought of {view.name}"
            self.life.memory.add_feed(at, "noticed", text)
