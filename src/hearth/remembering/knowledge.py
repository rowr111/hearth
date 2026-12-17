"""What the resident knows, filed by thing, and which of it matters right now.

Each thing is one line, linked to those one step from it (a find to where it was
found). A thing named, present, or sharing telling words with the moment is relevant,
and passes part of that on; only the most relevant few are handed over. Writing to
someone, nothing tied to anyone else goes; writing for anyone, nothing tied to a
person.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from hearth.mail.letters import Letter, Tally
from hearth.mail.people import KEEPER, name_of
from hearth.records import Records
from hearth.remembering.fixation import content_words, name_word, telling_words
from hearth.remembering.keys import (
    craft_key,
    find_key,
    letter_key,
    person_key,
    pin_key,
    place_key,
    settled_key,
    view_key,
)
from hearth.remembering.memory import DISTINGUISHING_SHARE, SHARED_WORDS
from hearth.resident.identity import DEFAULT_KEEPER
from hearth.town.clock import reflection_day, when_text
from hearth.town.world import Town
from hearth.words import join, shorten

# Relevance when the moment names a thing, when it is right there, and when it
# shares SHARED_WORDS telling words; PASSED_ON of it goes one step along links.
NAMED = 1.0
PRESENT = 0.8
SHARING = 0.5
PASSED_ON = 0.5

# At most this many things are handed over at a time, at most this long together.
MOST_THINGS = 5
MOST_CHARS = 1300

# Letters known per person, and a letter's opening words handed over (not just its
# first sentence, often only a greeting).
LETTERS_KNOWN = 20
LETTER_WORDS = 30
# And no more than this many characters of it.
LETTER_CHARS = 240

# Before anything that has a time, for ranking the things that have none last.
_TIMELESS = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class Thing:
    """Something the resident knows: `text` is the line handed over, `name_word`
    names it outright (none for letters and pins), `links` are the keys one step
    away, and `person` whom it is tied to."""

    key: str
    text: str
    words: frozenset[str]
    name_word: str | None = None
    links: frozenset[str] = frozenset()
    person: str | None = None
    at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Moment:
    """What it is thinking or writing about, with where, to whom and at what craft.
    `told` things are in front of it already: they pass relevance on but are not
    handed over again. `public` is for writing anyone may see."""

    text: str = ""
    place: str | None = None
    person: str | None = None
    craft: str | None = None
    told: frozenset[str] = frozenset()
    public: bool = False


class Knowledge:
    def __init__(
        self,
        town: Town,
        records: Records,
        keeper: str = DEFAULT_KEEPER,
        names: Collection[str] = (),
    ) -> None:
        """What it knows is in `records`; `names` never count as words a thing
        shares with the moment."""
        self.town = town
        self.records = records
        self.keeper = keeper
        self.names = names

    def known(self, moment: Moment, now: datetime) -> list[str]:
        """The lines of the things it knows that matter most to this moment."""
        return handed_over(relevant(self.things(now), moment, self.names))

    def things(self, now: datetime) -> list[Thing]:
        """Everything it knows, as it stands now, each linked both ways."""
        things = self._places() + self._finds(now) + self._crafts(now)
        things += self._letters(now) + self._pins(now) + self._settled(now)
        things += self._views(now)
        return _linked_both_ways(things)

    def _places(self) -> list[Thing]:
        crafts = self.records.crafts
        things = []
        for place in self.town.places.values():
            activities = self.town.activities_in(place)
            if crafts is not None:
                activities += crafts.activities_at(place.key)
            skills = {activity.skill for activity in activities if activity.skill}
            things.append(
                Thing(
                    key=place_key(place.key),
                    text=f"{place.name}: {place.description}",
                    words=self._words(
                        " ".join([place.name, place.description, *place.things])
                    ),
                    name_word=name_word(place.name),
                    links=frozenset(craft_key(skill) for skill in skills),
                )
            )
        return things

    def _finds(self, now: datetime) -> list[Thing]:
        finds = self.records.finds
        if finds is None:
            return []
        things = []
        for found in finds.kept():
            place = self.town.places.get(found.place)
            where = f" {place.where}" if place is not None else ""
            # How coming across it read, as it was kept, listed or made up.
            told = found.text
            things.append(
                Thing(
                    key=find_key(found.id),
                    text=(
                        f"{found.name}, which you found {when_text(found.at, now)}"
                        f"{where} and kept"
                    ),
                    words=self._words(f"{found.name} {told}"),
                    name_word=name_word(found.name),
                    links=frozenset({place_key(found.place)}),
                    at=found.looked_at or found.decided_at or found.at,
                )
            )
        return things

    def _crafts(self, now: datetime) -> list[Thing]:
        practice = self.records.practice
        if practice is None:
            return []
        return [
            Thing(
                key=craft_key(craft),
                text=f"{craft}: {standing}",
                words=self._words(craft),
                name_word=name_word(craft),
            )
            for craft, standing in practice.described(now).items()
        ]

    def _letters(self, now: datetime) -> list[Thing]:
        """The people who write to it, their notes it has read, and its replies."""
        records = self.records
        if records.letters is None:
            return []
        known = (
            records.people.known(self.keeper)
            if records.people is not None
            else {KEEPER: self.keeper}
        )
        # Only the notes it has read: the others it does not know of yet.
        tallies = records.letters.tallies(read=True)
        things = []
        for person, letters in records.letters.latest_known(LETTERS_KNOWN).items():
            name = name_of(person, known)
            things.append(self._person(person, name, letters, tallies.get(person), now))
            things += [self._letter(letter, name, now) for letter in letters]
        return things

    def _person(
        self,
        person: str,
        name: str,
        letters: Sequence[Letter],
        tally: Tally | None,
        now: datetime,
    ) -> Thing:
        """Someone who writes to it: notes read, since when, and its last reply."""
        replies = [letter for letter in letters if letter.direction == "from resident"]
        said = []
        if tally is not None:
            said.append(_notes_from(tally, now))
        if replies:
            said.append(f"you last wrote back {when_text(replies[-1].at, now)}")
        return Thing(
            key=person_key(person),
            text=f"{name}, who writes to you: {join(said)}",
            words=frozenset(),
            name_word=name_word(name),
            links=frozenset(letter_key(letter.id) for letter in letters),
            person=person,
            at=letters[-1].at,
        )

    def _letter(self, letter: Letter, name: str, now: datetime) -> Thing:
        when = when_text(letter.at, now)
        opening = _opening(letter.text)
        if letter.direction == "to resident":
            text = f'a note from {name}, {when}: "{opening}"'
        else:
            text = f'what you wrote back to {name}, {when}: "{opening}"'
        links = {person_key(letter.person)}
        if letter.in_reply_to is not None:
            links.add(letter_key(letter.in_reply_to))
        if letter.about_wish is not None:
            links.add(pin_key(letter.about_wish))
        return Thing(
            key=letter_key(letter.id),
            text=text,
            words=self._words(letter.text),
            links=frozenset(links),
            person=letter.person,
            at=letter.at,
        )

    def _pins(self, now: datetime) -> list[Thing]:
        board = self.records.board
        if board is None:
            return []
        return [
            Thing(
                key=pin_key(pin.id),
                text=(
                    f"a {pin.kind} you pinned on the noticeboard "
                    f'{when_text(pin.at, now)}: "{pin.text}"'
                ),
                words=self._words(pin.text),
                at=pin.at,
            )
            for pin in board.pinned()
        ]

    def _settled(self, now: datetime) -> list[Thing]:
        """What it has said about itself, named by what it is about ("color")."""
        settled = self.records.settled
        if settled is None:
            return []
        return [
            Thing(
                key=settled_key(statement.id),
                text=(
                    "you have said about yourself, "
                    f'{when_text(statement.said_at, now)}: "{statement.text}"'
                ),
                words=self._words(f"{statement.about} {statement.text}"),
                name_word=name_word(statement.about),
                at=statement.said_at,
            )
            for statement in settled.held()
        ]

    def _views(self, now: datetime) -> list[Thing]:
        """What it thinks of things in its life, linked to each, and how firmly."""
        views = self.records.views
        if views is None:
            return []
        day = reflection_day(now)
        return [
            Thing(
                key=view_key(view.id),
                text=(
                    f'what you think of {view.name} ({view.firmly(day)}): "{view.text}"'
                ),
                words=self._words(f"{view.name} {view.text}"),
                name_word=name_word(view.name),
                links=frozenset({view.subject}),
                at=view.formed_at,
            )
            for view in views.current()
        ]

    def _words(self, text: str) -> frozenset[str]:
        return content_words(text, self.names)


def relevant(
    things: Sequence[Thing], moment: Moment, names: Collection[str] = ()
) -> list[Thing]:
    """The things that matter to `moment`, most relevant and latest first, but those
    it may not be handed here and those already before it."""
    allowed = [thing for thing in things if _may_hand_over(thing, moment)]
    named = content_words(moment.text)
    telling = telling_words(
        content_words(moment.text, names),
        [thing.words for thing in allowed],
        DISTINGUISHING_SHARE,
    )
    present = {
        key
        for key in (
            place_key(moment.place) if moment.place else None,
            person_key(moment.person) if moment.person else None,
            craft_key(moment.craft) if moment.craft else None,
        )
        if key
    }
    direct = {
        thing.key: _relevance(thing, named, telling, present) for thing in allowed
    }
    relevance = dict(direct)
    for thing in allowed:
        for key in thing.links:
            if key in relevance:
                relevance[key] = max(relevance[key], PASSED_ON * direct[thing.key])
    ranked = [
        thing
        for thing in allowed
        if relevance[thing.key] > 0 and thing.key not in moment.told
    ]
    ranked.sort(key=lambda thing: thing.at or _TIMELESS, reverse=True)
    ranked.sort(key=lambda thing: relevance[thing.key], reverse=True)
    return ranked


def handed_over(ranked: Iterable[Thing]) -> list[str]:
    """The lines of the first MOST_THINGS things that fit in MOST_CHARS."""
    lines: list[str] = []
    size = 0
    for thing in ranked:
        if len(lines) == MOST_THINGS:
            break
        if size + len(thing.text) <= MOST_CHARS:
            lines.append(thing.text)
            size += len(thing.text)
    return lines


def _relevance(
    thing: Thing,
    named: frozenset[str],
    telling: frozenset[str],
    present: set[str],
) -> float:
    found = [0.0]
    if thing.name_word is not None and thing.name_word in named:
        found.append(NAMED)
    if thing.key in present:
        found.append(PRESENT)
    if len(thing.words & telling) >= SHARED_WORDS:
        found.append(SHARING)
    return max(found)


def _notes_from(tally: Tally, now: datetime) -> str:
    """How many notes someone wrote, and when ("their one note came yesterday")."""
    latest = when_text(tally.latest_at, now)
    if tally.notes == 1:
        return f"their one note came {latest}"
    first = when_text(tally.first_at, now)
    if first == latest:
        return f"their {tally.notes} notes came {latest}"
    return f"the first of their {tally.notes} notes came {first}, the latest {latest}"


def _opening(text: str) -> str:
    """The first LETTER_WORDS words of a letter, on one line, and no more than
    LETTER_CHARS characters (a Japanese letter has no spaces to count words by)."""
    return shorten(text, LETTER_WORDS, LETTER_CHARS)


def _may_hand_over(thing: Thing, moment: Moment) -> bool:
    """Writing to someone, nothing tied to anyone else; writing for anyone, nothing
    tied to a person."""
    if thing.person is None:
        return True
    if moment.public:
        return False
    return moment.person is None or thing.person == moment.person


def _linked_both_ways(things: Sequence[Thing]) -> list[Thing]:
    back: defaultdict[str, set[str]] = defaultdict(set)
    for thing in things:
        for key in thing.links:
            back[key].add(thing.key)
    return [replace(thing, links=thing.links | back[thing.key]) for thing in things]
