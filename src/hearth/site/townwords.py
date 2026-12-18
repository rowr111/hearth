"""The town's own words in each language: its places, activities and finds. English is
the town's own; each other language has content/<code>/town.toml, keyed as the town
is and checked when hearth starts.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from hearth.config import CONTENT_DIR
from hearth.errors import HearthError
from hearth.languages import ENGLISH, LANGUAGES
from hearth.toml_files import Entry, read_toml, same_keys
from hearth.town.finds import Find
from hearth.town.moves import Activity, Move
from hearth.town.world import Town

# The words a place has, and an activity, in every language.
PLACE_WORDS = ("name", "where", "go", "going")
ACTIVITY_WORDS = ("label", "doing")


class TownWordsError(HearthError):
    """A language's words for the town cannot be used as they are."""


@dataclass(frozen=True, slots=True)
class PlaceWords:
    """A place's words: "the garden", "in the garden" (in Japanese the bare name),
    "go to the garden" and "walking to the garden"."""

    name: str
    where: str
    go: str
    going: str


@dataclass(frozen=True, slots=True)
class ActivityWords:
    """An activity's words: "water the herbs" and "watering the herbs"."""

    label: str
    doing: str


@dataclass(frozen=True, slots=True)
class TownWords:
    """The town's words in one language: places by key, the rest by their English label
    or name, and `walks_to` each walk's place."""

    places: Mapping[str, PlaceWords]
    activities: Mapping[str, ActivityWords]
    finds: Mapping[str, str]
    walks_to: Mapping[str, str]

    def where(self, place: str) -> str:
        """How being at a place reads, or nothing if it is no longer in the town."""
        words = self.places.get(place)
        return words.where if words is not None else ""

    def move(self, label: str) -> str:
        """A move by its English label (as the thoughts keep it); one the town does not
        know, such as a craft's activity, stays as it is."""
        if label in self.activities:
            return self.activities[label].label
        if label in self.walks_to:
            return self.places[self.walks_to[label]].go
        return label

    def doing(self, move: Move) -> str:
        """How a move reads under way; an unknown one as the move has it."""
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
    """The town's words in every language, by code, each checked against the town."""
    english = english_words(town, finds)
    words = {ENGLISH: english}
    for code in LANGUAGES:
        if code != ENGLISH:
            words[code] = _language_words(_read(directory, code), code, english)
    return words


def town_wording_files(directory: Path = CONTENT_DIR) -> list[bytes]:
    """Each other language's file as it is, for page_version."""
    return [
        _path(directory, code).read_bytes() for code in LANGUAGES if code != ENGLISH
    ]


def _path(directory: Path, code: str) -> Path:
    return directory / code / "town.toml"


def _read(directory: Path, code: str) -> dict[str, object]:
    return read_toml(_path(directory, code), TownWordsError, "the town's words")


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
    found = Entry(finds, f"{where} [finds]", TownWordsError)
    named = {name: found.text(name) for name in finds}
    return TownWords(places, activities, named, english.walks_to)


def _entries(
    value: object, english: Mapping[str, object], fields: Sequence[str], where: str
) -> dict[str, dict[str, str]]:
    """A table of places or activities, each with exactly `fields`, keyed as English."""
    entries = {}
    for key, words in _same_keys(value, english, where).items():
        if not isinstance(words, dict) or set(words) != set(fields):
            raise TownWordsError(f"In {where}, {key!r} needs {list(fields)}.")
        entry = Entry(words, f"{where}, {key!r}", TownWordsError)
        entries[key] = {name: entry.text(name) for name in fields}
    return entries


def _same_keys(
    value: object, english: Mapping[str, object], where: str
) -> dict[str, object]:
    """A language's table, if it is one with the same keys as English's."""
    if not isinstance(value, dict):
        raise TownWordsError(f"{where} is missing: it is a table.")
    same_keys(value, english, TownWordsError, f"{where} must have what the town has")
    return value


def _walks_to(town: Town) -> dict[str, str]:
    """Which place each move that walks somewhere goes to, by its label."""
    return {place.go_label: key for key, place in town.places.items()}
