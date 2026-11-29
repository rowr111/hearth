"""The town's own words in each language the pages come in: how its places are
named and where being in them reads, how a walk to each reads, how its activities
are offered and read while under way, and what its finds are called.

English comes from the town itself (places.toml) and its finds (finds.toml), so it
is always the resident's own. Each other language has its own file,
content/<language>/town.toml, keyed as the town is (places by their key, activities
by their label, finds by their name), and checked when hearth starts: every place,
activity and find is there, each with all its words as text, and nothing else.
Each language's words are made to fit its own sentences in the pages' wording (see
words): in Japanese, a place's `where` is its bare name, since the sentences add
their own particles.

What the resident names itself, such as the activities of a craft it took up, is
not the town's, and keeps its own words (see the translations).
"""

import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from hearth.config import PROJECT_ROOT
from hearth.site.language import ENGLISH, LANGUAGES
from hearth.town.finds import Find
from hearth.town.moves import Activity, Move
from hearth.town.world import Town

CONTENT_DIR = PROJECT_ROOT / "content"
# The words a place has, and an activity, in every language.
PLACE_WORDS = ("name", "where", "go", "going")
ACTIVITY_WORDS = ("label", "doing")


class TownWordsError(ValueError):
    """A language's words for the town cannot be used as they are."""


@dataclass(frozen=True, slots=True)
class PlaceWords:
    """A place's name ("the garden"), how being there reads ("in the garden"), the
    move that goes there ("go to the garden") and how the walk reads while under
    way ("walking to the garden")."""

    name: str
    where: str
    go: str
    going: str


@dataclass(frozen=True, slots=True)
class ActivityWords:
    """An activity as it is offered ("water the herbs") and as it reads while under
    way ("watering the herbs")."""

    label: str
    doing: str


@dataclass(frozen=True, slots=True)
class TownWords:
    """The town's words in one language: its places by key, its activities by their
    English label, its finds by their English name, and which place each move that
    walks somewhere goes to, by that move's English label."""

    places: Mapping[str, PlaceWords]
    activities: Mapping[str, ActivityWords]
    finds: Mapping[str, str]
    walks_to: Mapping[str, str]

    def where(self, place: str) -> str:
        """How being at a place reads, or nothing if it is no longer in the town."""
        words = self.places.get(place)
        return words.where if words is not None else ""

    def move(self, label: str) -> str:
        """A move it chose, by its English label (as the thoughts keep it): an
        activity, or a walk to a place; anything else, such as an activity of a
        craft it took up, as it is."""
        if label in self.activities:
            return self.activities[label].label
        if label in self.walks_to:
            return self.places[self.walks_to[label]].go
        return label

    def doing(self, move: Move) -> str:
        """How a move reads while under way; one the town does not know, as the
        move itself has it."""
        if isinstance(move, Activity):
            words = self.activities.get(move.label)
            return words.doing if words is not None else move.doing
        place = self.places.get(move.destination)
        return place.going if place is not None else move.doing

    def find(self, name: str) -> str:
        """A find, by its English name; one no longer listed, as it is."""
        return self.finds.get(name, name)


def english_words(town: Town, finds: Sequence[Find]) -> TownWords:
    """The town's words in English: its own."""
    places = {
        key: PlaceWords(place.name, place.where, place.go_label, place.going)
        for key, place in town.places.items()
    }
    activities = {
        activity.label: ActivityWords(activity.label, activity.doing)
        for place in town.places.values()
        for activity in town.activities_in(place)
    }
    return TownWords(
        places, activities, {find.name: find.name for find in finds}, _walks_to(town)
    )


def load_town_words(
    town: Town, finds: Sequence[Find], directory: Path = CONTENT_DIR
) -> dict[str, TownWords]:
    """The town's words in every language, by its code, each checked against the
    town and its finds (see above)."""
    english = english_words(town, finds)
    words = {ENGLISH: english}
    for code in LANGUAGES:
        if code != ENGLISH:
            words[code] = _language_words(_read(directory, code), code, english)
    return words


def town_wording_files(directory: Path = CONTENT_DIR) -> list[bytes]:
    """Each other language's file as it is: part of what an open Town page holds on
    to (see page_version)."""
    return [
        _path(directory, code).read_bytes() for code in LANGUAGES if code != ENGLISH
    ]


def _path(directory: Path, code: str) -> Path:
    return directory / code / "town.toml"


def _read(directory: Path, code: str) -> dict[str, object]:
    path = _path(directory, code)
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise TownWordsError(
            f"Could not read the town's words in {path}: {error}"
        ) from None


def _language_words(
    data: Mapping[str, object], code: str, english: TownWords
) -> TownWords:
    where = f"{code}/town.toml"
    unknown = sorted(set(data) - {"places", "activities", "finds"})
    if unknown:
        raise TownWordsError(f"In {where}, there is no {unknown} to give words for.")
    places = {
        key: PlaceWords(**words)
        for key, words in _entries(
            data.get("places"), english.places, PLACE_WORDS, f"{where} [places]"
        ).items()
    }
    activities = {
        label: ActivityWords(**words)
        for label, words in _entries(
            data.get("activities"),
            english.activities,
            ACTIVITY_WORDS,
            f"{where} [activities]",
        ).items()
    }
    finds = _same_keys(data.get("finds"), english.finds, f"{where} [finds]")
    named = {
        name: _text(said, f"In {where} [finds], {name!r}")
        for name, said in finds.items()
    }
    return TownWords(places, activities, named, english.walks_to)


def _entries(
    value: object, english: Mapping[str, object], fields: Sequence[str], where: str
) -> dict[str, dict[str, str]]:
    """A table of the town's places or activities, each with exactly `fields`, all
    text, and the same keys as English."""
    entries = {}
    for key, words in _same_keys(value, english, where).items():
        if not isinstance(words, dict) or set(words) != set(fields):
            raise TownWordsError(f"In {where}, {key!r} needs {list(fields)}.")
        entries[key] = {
            name: _text(words[name], f"In {where}, {key!r}'s {name}") for name in fields
        }
    return entries


def _same_keys(
    value: object, english: Mapping[str, object], where: str
) -> dict[str, object]:
    """A language's table, if it is one with the same keys as English's."""
    if not isinstance(value, dict):
        raise TownWordsError(f"{where} is missing: it is a table.")
    missing = sorted(set(english) - set(value))
    unknown = sorted(set(value) - set(english))
    if missing or unknown:
        raise TownWordsError(
            f"{where} must have what the town has: missing {missing}, unknown "
            f"{unknown}."
        )
    return value


def _text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TownWordsError(f"{what} must be some text.")
    return value


def _walks_to(town: Town) -> dict[str, str]:
    """Which place each move that walks somewhere goes to, by its label."""
    return {place.go_label: key for key, place in town.places.items()}
