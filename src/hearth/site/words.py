"""The pages' own wording in each language, from web/words/<code>.toml, by dotted key.
English is the one the others follow: each other language has the same entries with
the same named places, checked when hearth starts.
"""

import string
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from hearth.config import PROJECT_ROOT
from hearth.errors import HearthError
from hearth.languages import ENGLISH, LANGUAGES
from hearth.toml_files import read_toml, same_keys

WORDS_DIR = PROJECT_ROOT / "web" / "words"

# For each language, which plural form a number takes, and the forms it needs.
PLURALS: Mapping[str, tuple[Callable[[int], str], frozenset[str]]] = {
    "en": (lambda n: "one" if n == 1 else "other", frozenset({"one", "other"})),
    "ja": (lambda n: "other", frozenset({"other"})),
}
# The names a plural form can have (Unicode's names for them), which tell a table
# of plural forms from a table of entries.
FORM_NAMES = frozenset({"zero", "one", "two", "few", "many", "other"})

type Entry = str | Mapping[str, str]


class WordsError(HearthError):
    """The wording cannot be used as it is."""


@dataclass(frozen=True, slots=True)
class Words:
    """The pages' wording in one language, by key."""

    language: str
    entries: Mapping[str, Entry]

    def say(self, key: str, /, count: int | None = None, **values: object) -> str:
        """The wording at `key`, filled in from `values`; `count` also fills {count} and
        picks the plural form."""
        if count is not None:
            values["count"] = count
        return self._text(key, count).format_map(values)

    def parts(
        self, key: str, /, count: int | None = None, **parts: object
    ) -> list[object]:
        """The wording at `key` as parts, for a sentence holding more than text (a time
        with its tooltip): its text and `parts` by turns, text joined as join_parts."""
        if count is not None:
            parts["count"] = count
        pieces: list[object] = []
        for text, place, _, _ in string.Formatter().parse(self._text(key, count)):
            pieces += (text,) if place is None else (text, parts[place])
        return join_parts(pieces)

    def _text(self, key: str, count: int | None) -> str:
        """The wording at `key`, in its plural form for `count` if it has them."""
        entry = self.entries[key]
        if isinstance(entry, str):
            return entry
        if count is None:
            raise TypeError(f"The wording {key!r} changes with a number: give it one.")
        form, _ = PLURALS[self.language]
        return entry[form(count)]


def join_parts(pieces: Iterable[object]) -> list[object]:
    """Runs of text in `pieces` joined (numbers as text) and empty text dropped."""
    joined: list[object] = []
    for piece in pieces:
        if isinstance(piece, int):
            piece = str(piece)
        if isinstance(piece, str) and joined and isinstance(joined[-1], str):
            joined[-1] += piece
        elif piece != "":
            joined.append(piece)
    return joined


def load_words(directory: Path = WORDS_DIR) -> dict[str, Words]:
    """The pages' wording in every language, by code, checked against English."""
    english = _entries(_read(directory, ENGLISH), ENGLISH)
    wording = {ENGLISH: Words(ENGLISH, english)}
    for code in LANGUAGES:
        if code != ENGLISH:
            entries = _entries(_read(directory, code), code)
            _check_against(english, entries, code)
            wording[code] = Words(code, entries)
    return wording


def wording_files(directory: Path = WORDS_DIR) -> list[bytes]:
    """The wording files as they are, in the languages' order, for page_version."""
    return [(directory / f"{code}.toml").read_bytes() for code in LANGUAGES]


def _read(directory: Path, code: str) -> dict[str, object]:
    return read_toml(directory / f"{code}.toml", WordsError, "the wording")


def _entries(
    data: Mapping[str, object], code: str, prefix: str = ""
) -> dict[str, Entry]:
    """A language's entries by dotted key, each checked on its own."""
    entries: dict[str, Entry] = {}
    for name, value in data.items():
        key = f"{prefix}{name}"
        if isinstance(value, str):
            _named_places(value, key, code)
            entries[key] = value
        elif isinstance(value, dict) and value and set(value) <= FORM_NAMES:
            _, needed = PLURALS[code]
            if set(value) != needed:
                raise WordsError(
                    f"In {code}.toml, {key!r} needs the plural forms "
                    f"{sorted(needed)}, not {sorted(value)}."
                )
            for form, text in value.items():
                if not isinstance(text, str):
                    raise WordsError(f"In {code}.toml, {key}.{form} is not text.")
                _named_places(text, f"{key}.{form}", code)
            entries[key] = dict(value)
        elif isinstance(value, dict):
            entries |= _entries(value, code, f"{key}.")
        else:
            raise WordsError(f"In {code}.toml, {key!r} is not wording: {value!r}.")
    return entries


def _named_places(text: str, key: str, code: str) -> frozenset[str]:
    """The named places in a piece of wording, each a plain name."""
    try:
        parts = list(string.Formatter().parse(text))
    except ValueError as error:
        raise WordsError(f"In {code}.toml, {key!r} cannot be read: {error}.") from None
    names = set()
    for _, field, spec, conversion in parts:
        if field is None:
            continue
        if not field.isidentifier() or spec or conversion:
            raise WordsError(
                f"In {code}.toml, {key!r} has {{{field}}}: a named place is a plain "
                "name, as {name}."
            )
        names.add(field)
    return frozenset(names)


def _all_places(entry: Entry, key: str, code: str) -> frozenset[str]:
    """The named places in an entry, in any of its forms."""
    texts = [entry] if isinstance(entry, str) else list(entry.values())
    return frozenset().union(*(_named_places(text, key, code) for text in texts))


def _check_against(
    english: Mapping[str, Entry], entries: Mapping[str, Entry], code: str
) -> None:
    """A language has English's entries and nothing more, with the same named places,
    and its plural forms wherever English's wording has them."""
    same_keys(
        entries,
        english,
        WordsError,
        f"{code}.toml must have the same entries as {ENGLISH}.toml",
    )
    _, needed = PLURALS[code]
    for key, entry in english.items():
        other = entries[key]
        if isinstance(entry, str) and not isinstance(other, str):
            raise WordsError(
                f"In {code}.toml, {key!r} has plural forms, but in English it does "
                "not change with a number."
            )
        if (
            not isinstance(entry, str)
            and isinstance(other, str)
            and needed != {"other"}
        ):
            raise WordsError(
                f"In {code}.toml, {key!r} needs the plural forms {sorted(needed)}."
            )
        theirs, ours = _all_places(entry, key, ENGLISH), _all_places(other, key, code)
        if theirs != ours:
            raise WordsError(
                f"In {code}.toml, {key!r} has the named places {sorted(ours)}, but "
                f"English has {sorted(theirs)}."
            )
