"""The pages' own wording, in each language they come in (see language).

The wording lives in web/words/, one TOML file per language (en.toml, ja.toml), by
key: tables group it by where it shows, so "panels.right_now" is `right_now` in the
[panels] table. Each entry is plain text, which the pages escape, with named places
for what goes in ("{name}'s days"; a link goes into a sentence the same way, see
Words.html); a whole sentence is one entry, so each language
puts its words in its own order. Wording that changes with a number is a table of
its plural forms, as many as the language has: English two ("one" and "other"),
Japanese one ("other"), which may then be a plain entry.

The files are checked when hearth starts, as the map is: English is the one the
others follow, and each other language has every entry English has and nothing
more, each with the same named places; a named place is a plain name ("{name}",
never "{name.x}", "{0}" or "{count:>3}"); and each language has the plural forms it
needs.
"""

import html
import string
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from hearth.config import PROJECT_ROOT
from hearth.site.language import ENGLISH, LANGUAGES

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


class WordsError(ValueError):
    """The wording cannot be used as it is."""


@dataclass(frozen=True, slots=True)
class Words:
    """The pages' wording in one language, by key."""

    language: str
    entries: Mapping[str, Entry]

    def say(self, key: str, /, count: int | None = None, **values: object) -> str:
        """The wording at `key`, its named places filled from `values`; for
        wording that changes with a number, the form for `count`, which also fills
        {count}. Plain text: the page escapes it."""
        if count is not None:
            values["count"] = count
        return self._text(key, count).format_map(values)

    def html(self, key: str, /, count: int | None = None, **parts: object) -> str:
        """The wording at `key` as HTML, for a sentence with something like a link
        in it: its own text escaped, and its named places filled with `parts`,
        which are HTML already (so any text among them is escaped first). `count`
        is as for say."""
        if count is not None:
            parts["count"] = count
        return html.escape(self._text(key, count), quote=True).format_map(parts)

    def parts(
        self, key: str, /, count: int | None = None, **parts: object
    ) -> list[object]:
        """The wording at `key` in parts, for a sentence with something in it that
        is not text, such as a time the app shows with its tooltip: its own text,
        with what `parts` gives for each named place put in it as it is. Text, or a
        number, given for a place joins the text around it, so the parts are text
        and the rest by turns. `count` is as for say."""
        if count is not None:
            parts["count"] = count
        pieces: list[object] = []
        for text, place, _, _ in string.Formatter().parse(self._text(key, count)):
            for piece in (text,) if place is None else (text, parts[place]):
                if isinstance(piece, int):
                    piece = str(piece)
                if isinstance(piece, str) and pieces and isinstance(pieces[-1], str):
                    pieces[-1] += piece
                elif piece != "":
                    pieces.append(piece)
        return pieces

    def _text(self, key: str, count: int | None) -> str:
        """The wording at `key`, in its form for `count` if it changes with a
        number."""
        entry = self.entries[key]
        if isinstance(entry, str):
            return entry
        if count is None:
            raise TypeError(f"The wording {key!r} changes with a number: give it one.")
        form, _ = PLURALS[self.language]
        return entry[form(count)]


def load_words(directory: Path = WORDS_DIR) -> dict[str, Words]:
    """The pages' wording in every language, by its code, checked (see above)."""
    english = _entries(_read(directory, ENGLISH), ENGLISH)
    wording = {ENGLISH: Words(ENGLISH, english)}
    for code in LANGUAGES:
        if code != ENGLISH:
            entries = _entries(_read(directory, code), code)
            _check_against(english, entries, code)
            wording[code] = Words(code, entries)
    return wording


def wording_files(directory: Path = WORDS_DIR) -> list[bytes]:
    """The wording files as they are, in the languages' order: part of what an open
    Town page holds on to (see page_version)."""
    return [(directory / f"{code}.toml").read_bytes() for code in LANGUAGES]


def _read(directory: Path, code: str) -> dict[str, object]:
    path = directory / f"{code}.toml"
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise WordsError(f"Could not read the wording in {path}: {error}") from None


def _entries(
    data: Mapping[str, object], code: str, prefix: str = ""
) -> dict[str, Entry]:
    """Every entry in a language's file, by its dotted key, each checked on its own:
    plain text with plain named places, or the plural forms the language needs."""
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
    """A language has what English has, and nothing more: the same entries, each
    with the same named places, and its own plural forms wherever English's
    wording changes with a number."""
    missing = sorted(set(english) - set(entries))
    unknown = sorted(set(entries) - set(english))
    if missing or unknown:
        raise WordsError(
            f"{code}.toml must have the same entries as {ENGLISH}.toml: "
            f"missing {missing}, unknown {unknown}."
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
