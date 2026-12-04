"""What the resident knows, filed by thing, and which of it matters right now.

What it knows is built fresh from the database whenever it thinks or writes: the places
in town, the things it found and kept, its crafts, the people who write to it, the
notes it has read from them, what it has said (its replies, and what it has pinned on
the noticeboard), what it has settled about itself (see settled), and what it thinks
of the places, crafts and interests in its life (see views), these last two tied to
nobody. Each thing is one line, linked to the things one step from it: a
find to where it was found, a place to the crafts practiced there, a person to their
notes and its replies to them, a note to the reply it got and to the pin it answers.

Each time, every thing is given a relevance for the moment: named outright by what it
is responding to, right there (where it is, who it is writing to, the craft it is
practicing), or sharing distinguishing words with it, judged the way recall by words
judges them. A relevant thing passes part of its relevance one step along its links.
Only the most relevant few, within a fixed size, are handed over, so prompts stay
bounded however much it comes to know.

Every conversation is private: writing to someone, nothing tied to anyone else is
handed over, and writing what anyone may see, such as a pin, nothing tied to any person.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from hearth.mail.board import Board
from hearth.mail.letters import Letter, Letters, Tally
from hearth.mail.people import KEEPER, People, name_of
from hearth.remembering.fixation import (
    content_words,
    content_words_in_order,
    telling_words,
)
from hearth.remembering.memory import DISTINGUISHING_SHARE, SHARED_WORDS
from hearth.resident.crafts import Crafts
from hearth.resident.identity import DEFAULT_KEEPER
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.town.clock import reflection_day, when_text
from hearth.town.finds import Finds
from hearth.town.world import Town
from hearth.words import join, shorten

if TYPE_CHECKING:
    # Views are named as what it knows is named, so they import from here.
    from hearth.resident.views import Views

# How relevant a thing is when what the resident is responding to names it outright
# (has the last word of its name, which says most what it is: "marble" for an old
# glass marble, "stream" for the path by the stream), when it is right there, and when
# it shares at least SHARED_WORDS distinguishing words with it. A relevant thing
# passes PASSED_ON of its relevance to each thing one step from it, and no further.
NAMED = 1.0
PRESENT = 0.8
SHARING = 0.5
PASSED_ON = 0.5

# At most this many things are handed over at a time, at most this long together.
MOST_THINGS = 5
MOST_CHARS = 1300

# How many of the latest letters to and from each person it knows, and how many of a
# letter's opening words are handed over (its first sentence is often only a
# greeting).
LETTERS_KNOWN = 20
LETTER_WORDS = 30
# And no more than this many characters of it, as a diary excerpt (see words.excerpt).
LETTER_CHARS = 240

# Before anything that has a time, for ranking the things that have none last.
_TIMELESS = datetime.min.replace(tzinfo=UTC)


def place_key(place: str) -> str:
    """The key of a place, by the place's own key."""
    return f"place:{place}"


def craft_key(craft: str) -> str:
    return f"craft:{craft}"


def person_key(person: str) -> str:
    return f"person:{person}"


def letter_key(letter_id: int) -> str:
    return f"letter:{letter_id}"


def pin_key(pin_id: int) -> str:
    return f"pin:{pin_id}"


def settled_key(statement_id: int) -> str:
    return f"settled:{statement_id}"


def view_key(view_id: int) -> str:
    return f"view:{view_id}"


@dataclass(frozen=True, slots=True)
class Thing:
    """Something the resident knows. `key` is internal and never shown; `text` is
    the line handed over. `name_word` is the word that names it outright (none for
    notes and what it said, which only their words bring up), and `words` are the
    content words of all of it, for sharing words. `links` are the keys of the
    things one step from it, `person` the internal key of the person it is tied to,
    if any, and `at` when it last came up, if that is known."""

    key: str
    text: str
    words: frozenset[str]
    name_word: str | None = None
    links: frozenset[str] = frozenset()
    person: str | None = None
    at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Moment:
    """What the resident is thinking or writing about. `text` is what it is
    responding to (a letter, what it noticed); `place` is the key of where it is,
    `person` the key of whom it is writing to, and `craft` the craft it is
    practicing, if any. `told` are the keys of things already in front of it, which
    pass their relevance on but are not handed over again. `public` is for writing
    that anyone may see."""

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
        keeper: str = DEFAULT_KEEPER,
        names: Collection[str] = (),
        finds: Finds | None = None,
        letters: Letters | None = None,
        board: Board | None = None,
        practice: Practice | None = None,
        crafts: Crafts | None = None,
        settled: Settled | None = None,
        views: Views | None = None,
        people: People | None = None,
    ) -> None:
        """`keeper` is the Keeper's name. `names` (the resident's own, the Keeper's)
        never count as words a thing shares with what it is responding to. `people`
        names everyone else who writes to it."""
        self.town = town
        self.keeper = keeper
        self.names = names
        self.finds = finds
        self.letters = letters
        self.board = board
        self.practice = practice
        self.crafts = crafts
        self.settled = settled
        self.views = views
        self.people = people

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
        things = []
        for place in self.town.places.values():
            activities = self.town.activities_in(place)
            if self.crafts is not None:
                activities += self.crafts.activities_at(place.key)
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
        if self.finds is None:
            return []
        things = []
        for found in self.finds.kept():
            place = self.town.places.get(found.place)
            where = f" {place.where}" if place is not None else ""
            # How coming across it read, as it was kept, listed or made up.
            told = found.text
            things.append(
                Thing(
                    key=f"find:{found.id}",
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
        if self.practice is None:
            return []
        return [
            Thing(
                key=craft_key(craft),
                text=f"{craft}: {standing}",
                words=self._words(craft),
                name_word=name_word(craft),
            )
            for craft, standing in self.practice.described(now).items()
        ]

    def _letters(self, now: datetime) -> list[Thing]:
        """The people who write to it, the notes it has read from them, and its
        replies."""
        if self.letters is None:
            return []
        known = (
            self.people.known(self.keeper)
            if self.people is not None
            else {KEEPER: self.keeper}
        )
        # Only the notes it has read: the others it does not know of yet.
        tallies = self.letters.tallies(read=True)
        things = []
        for person in self.letters.people():
            name = name_of(person, known)
            letters = [
                letter
                for letter in self.letters.recent(person, LETTERS_KNOWN)
                if letter.direction == "from resident" or letter.read_at is not None
            ]
            if not letters:
                continue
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
        """Someone who writes to it: how many notes it has read from them, since
        when, and when it last wrote back."""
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
        if self.board is None:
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
            for pin in self.board.pinned()
        ]

    def _settled(self, now: datetime) -> list[Thing]:
        """What it has said about itself, named by what it is about ("color" for
        its favorite color)."""
        if self.settled is None:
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
            for statement in self.settled.held()
        ]

    def _views(self, now: datetime) -> list[Thing]:
        """What it thinks of the places, crafts and interests in its life, each
        named as its subject is and linked to it, with how firmly it thinks so."""
        if self.views is None:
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
            for view in self.views.current()
        ]

    def _words(self, text: str) -> frozenset[str]:
        return content_words(text, self.names)


def relevant(
    things: Sequence[Thing], moment: Moment, names: Collection[str] = ()
) -> list[Thing]:
    """The things that matter to this moment, the most relevant first and the latest
    first among equals: none that do not matter at all, none that may not be handed
    over here, and none already in front of it."""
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


def name_word(name: str) -> str | None:
    """The word that names a thing outright: the last content word of its name,
    which says most what it is, or None if it has none ("someone"). The same every
    time, even when one written word holds several ("pocket-watch")."""
    words = content_words_in_order(name)
    return words[-1] if words else None


def handed_over(ranked: Iterable[Thing]) -> list[str]:
    """The lines of the first MOST_THINGS things that fit within MOST_CHARS
    together."""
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
    """How many notes someone has written, and when: "their one note came
    yesterday", "the first of their 12 notes came 30 days ago, the latest
    yesterday"."""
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
    """Writing to someone, nothing tied to anyone else; writing what anyone may see,
    nothing tied to any person."""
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
