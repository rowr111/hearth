"""The night's look back (see thinking.reflection): once a day, on falling asleep or at
4 am at the latest, the resident looks back on its day, and what it makes of it
changes what it believes, keeps and lets fade, its lines about itself, its threads,
interests and crafts, what it has settled about itself, and its views."""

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
from hearth.remembering.knowledge import craft_key, place_key
from hearth.remembering.memory import BIG_STRENGTH, PERSON_STRENGTH
from hearth.resident.character import Character
from hearth.resident.crafts import PracticeNote
from hearth.resident.evidence import borne_out_by
from hearth.resident.interests import MAX_INTERESTS, TIRED_CAP, TIRED_DAYS, TIRED_REST
from hearth.resident.settled import Settled
from hearth.resident.views import (
    ON_MIND_DAYS,
    SAID_SHOWN,
    SUBJECTS_SHOWN,
    Subject,
    Views,
    interest_key,
    on_its_mind,
)
from hearth.storage import load_state_value, transaction
from hearth.thinking.reflection import (
    OnMind,
    ReflectionContext,
    ReflectionUnavailable,
    Reflector,
    Written,
    memorable,
)
from hearth.thinking.reflection_answer import Reflection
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

# A night's look back that could not be done (the model could not be reached) is
# tried again this long after, in town time.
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
        character: Character | None = None,
        diary: Diary | None = None,
        letters: Letters | None = None,
        board: Board | None = None,
        settled: Settled | None = None,
        views: Views | None = None,
        works: Works | None = None,
    ) -> None:
        """`reflector` looks back on the day with it; without one, and the life's
        `growth`, it does not. `character` keeps its lines about itself, `settled`
        what it has settled about itself, and `views` what it thinks of the places,
        crafts and interests in its life. Its diary, and what it wrote in `letters`
        and pinned on the `board`, are what it looks back on of its own words, with
        its notes on its crafts, from `crafting`. `works` keeps what it makes, and
        what of it has gone out into the world, which masters its hobbies (see
        resident.interests' master); without it, none is mastered."""
        self.life = life
        self.crafting = crafting
        self.reflector = reflector
        self.character = character
        self.diary = diary
        self.letters = letters
        self.board = board
        self.settled = settled
        self.views = views
        self.works = works
        reflected = load_state_value(life.conn, "reflection") or {}
        self.reflected_day = (
            date.fromisoformat(reflected["day"]) if reflected.get("day") else None
        )
        # A day it could not look back on (the model could not be reached), and when
        # to try again; after a restart, 4 am tries it anyway.
        self._try_again: tuple[date, datetime] | None = None

    def reflect_if_due(self, now: datetime, falling_asleep: bool = False) -> bool:
        """Reflect once a day: on falling asleep, or at 4 am at the latest.

        Returns True if it reflected.
        """
        if self.reflector is None or self.life.growth is None:
            return False
        today = reflection_day(now)
        due = today if falling_asleep else today - timedelta(days=1)
        # Falling asleep soon after the day turns at 4 am ends the night of the day
        # before: there is nothing yet to look back on of the day just begun.
        start, _ = reflection_span(today)
        if falling_asleep and now - start < STILL_LAST_NIGHT:
            due = today - timedelta(days=1)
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
        """Look back on a day: update what the resident believes, keep the moments
        that mattered, revise the lines it holds about itself, open, move on and close
        its threads, feed its interests, settle what it said about itself, form and
        change its views of what was on its mind, and keep its summary of the day and
        its notes for tomorrow. Returns False if it could not be done just now."""
        life, crafting = self.life, self.crafting
        growth, memory = life.growth, life.memory
        if self.reflector is None or growth is None:
            return False
        crafts, practice, know_how = (
            crafting.crafts,
            crafting.practice,
            crafting.know_how,
        )
        threads, interests, nights = life.threads, life.interests, life.nights
        crafting.set_aside_idle(at)
        entries = []
        if self.diary is not None:
            for calendar_day in (day, day + timedelta(days=1)):
                entries += [
                    entry
                    for entry in self.diary.entries_on(calendar_day)
                    if reflection_day(entry.at) == day
                ]
        start, end = reflection_span(day)
        written = self._written_between(start, end)
        notes = crafts.notes_between(start, end) if crafts else []
        context = ReflectionContext(
            day=day,
            diary_entries=entries,
            stats=growth.stats(),
            beliefs=growth.beliefs(),
            practice=practice.described(at) if practice else {},
            memories=memorable(memory.memories_between(start, end, at)),
            own_lines=self.character.own_lines() if self.character else (),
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
        try:
            reflection = self.reflector.reflect(context)
        except ReflectionUnavailable:
            # The day is not marked as looked back on, and nothing else of the
            # night's is done, until it can be.
            self._try_again = (day, at + TRY_REFLECTING_AGAIN_AFTER)
            log.info("Will try looking back on day %d again later.", day_of(day))
            return False
        new = []
        # Everything the night changes goes in together, or none of it.
        with transaction(life.conn):
            kept = memory.keep_well_recalled(at)
            if reflection is None:
                self._let_lines_fade(at)
                self._let_threads_drift(at)
                self._let_interests_fade(day, at)
                self._master_interests(day, at)
                self._hold_and_fade_views(day, at)
            else:
                for keep in reflection.keep:
                    kept += memory.keep(keep.memory_id, at, keep.words)
                if reflection.beliefs is not None:
                    new = growth.replace_beliefs(reflection.beliefs, at)
                place = life.world.state.location
                for belief in new:
                    text = f'came to believe: "{belief.text}"'
                    memory.note(at, "noticed", text, place, BELIEF_MEMORY_STRENGTH)
                self._revise_character(reflection, context, at)
                self._let_lines_fade(at)
                self._revise_threads(reflection, context, at)
                self._let_threads_drift(at)
                self._revise_interests(reflection, context, at)
                self._let_interests_fade(day, at)
                self._master_interests(day, at)
                crafting.ask(reflection, context, at)
                crafting.take_up(reflection, at)
                crafting.revise_know_how(reflection, context, at)
                self._settle(reflection, context, at)
                self._revise_views(reflection, context, at)
                self._hold_and_fade_views(day, at)
                for half in reflection.half_remembered:
                    memory.half_remember(half.memory_id, half.words)
                self._remember_night(day, reflection, at)
        # Only once it is all in is the day looked back on: if it fails partway, it
        # is tried again on a later tick.
        self._try_again = None
        self.reflected_day = day
        if reflection is None:
            log.info(
                "Reflected on day %d; beliefs left as they were; %d memories kept.",
                day_of(day),
                kept,
            )
            return True
        log.info(
            "Reflected on day %d: %d beliefs held, %d new; %d memories kept; %d lines "
            "of its own; %d threads open; %d interests.",
            day_of(day),
            len(growth.beliefs()),
            len(new),
            kept,
            len(self.character.own_lines()) if self.character else 0,
            len(threads.open_threads()) if threads else 0,
            len(interests.active(day)) if interests else 0,
        )
        return True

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
        the world (see resident.interests' master), each a big memory."""
        interests, works = self.life.interests, self.works
        if interests is None or works is None:
            return
        place = self.life.world.state.location
        for interest in interests.master(day, at, works.gone_out_about):
            self.life.memory.note(
                at,
                "noticed",
                f'mastered "{interest.name}"',
                place,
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
        place = self.life.world.state.location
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
                text,
                place,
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
        place = self.life.world.state.location
        for line in revision.added:
            text = f'learned about itself: "{line.text}"'
            self.life.memory.note(at, "noticed", text, place, CHARACTER_MEMORY_STRENGTH)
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
                at, "noticed", text, self.life.world.state.location, SETTLED_STRENGTH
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
        """Note what was on its mind today, from its own words, and gather what
        reflection may form a view of or change its mind about: what was on its mind
        today and on enough days lately, or that it already thinks something of."""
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
            self.life.memory.note(
                at, "noticed", text, self.life.world.state.location, VIEW_STRENGTH
            )

    def _hold_and_fade_views(self, day: date, at: datetime) -> None:
        """Its views of what was on its mind today hold up, and those left unthought
        too long lapse."""
        if self.views is None:
            return
        self.views.hold(day)
        for view in self.views.fade(day, at):
            text = f"let go of what it thought of {view.name}"
            self.life.memory.add_feed(at, "noticed", text)
