"""What the small model makes up, a find, a gift or a happening, holds up as one short
line that never calls the resident by its kind: the limits and checks they share."""

import logging
from collections.abc import Sequence
from typing import Any, NamedTuple

from hearth.remembering.fixation import content_words, too_close
from hearth.thinking.answers import line_of

log = logging.getLogger(__name__)

# A thing's name is a few words, and its whole line, or a happening, one short line.
MAX_NAME_WORDS = 8
MAX_WORDS = 16
MAX_CHARS = 120
# What is wrong with a broken one is a short clause.
MAX_WRONG_WORDS = 10
# What a name begins with, so "kept a blue feather" reads right.
ARTICLES = ("a ", "an ", "some ")
# Main words a broken thing's line shares with its fault before it counts as telling
# it, which only `wrong` may.
SAID_WRONG_WORDS = 2

# A thing's name, and the rest of its line after the name.
THING = {"name": {"type": "string"}, "rest": {"type": "string"}}
# A broken one says what is wrong with it too.
BROKEN_THING = {**THING, "wrong": {"type": "string"}}

# The fault of a broken find or a gift to mend, as the instructions say it.
MENDABLE = (
    "a small, everyday fault that patient paws and simple tools could mend at a "
    "workbench: a hinge come loose, a button missing, a cog that slips. Never "
    "anything sharp, jagged or dangerous, such as broken glass."
)


class Thing(NamedTuple):
    """A find or gift made up: its name, its whole line, and what is wrong, if
    broken."""

    name: str
    line: str
    wrong: str | None = None


def made_up_thing(
    data: Any, broken: bool, avoid: Sequence[str], species: str, what: str
) -> Thing | None:
    """The find or gift the model made up, or None, logged as `what`, if it does
    not hold up."""
    try:
        name = line_of(data["name"])
        rest = line_of(data["rest"])
        wrong = line_of(data["wrong"]) if broken else None
    except (KeyError, TypeError) as error:
        log.warning("The %s could not be used: %s", what, error)
        return None
    if not is_name(name):
        log.warning("The %s had no proper name: %r", what, name)
        return None
    rest = _after_name(rest, name)
    line = joined(name, rest)
    if not one_short_line(line, data["rest"]):
        log.warning("The %s was not one short line: %r", what, line)
        return None
    if wrong is not None and (
        not wrong or len(wrong.split()) > MAX_WRONG_WORDS or len(wrong) > MAX_CHARS
    ):
        log.warning("What is wrong with the %s was not short: %r", what, wrong)
        return None
    if wrong is not None and says_wrong(rest, wrong):
        log.warning("The %s said what is wrong with it in its line: %r", what, line)
        return None
    if calls_it(species, line, wrong or ""):
        log.warning("The %s called it the %s: %r", what, species, line)
        return None
    if too_close(name, avoid):
        log.info("The %s was too like one it has: %r", what, name)
        return None
    return Thing(name, line, wrong)


def is_name(name: str) -> bool:
    """Whether a name holds up: a few words beginning with "a", "an" or "some"."""
    return name.lower().startswith(ARTICLES) and len(name.split()) <= MAX_NAME_WORDS


def one_short_line(line: str, answered: str) -> bool:
    """Whether a made-up `line` is one short line: some words, within MAX_WORDS and
    MAX_CHARS, and no line break in what the model `answered`."""
    return (
        bool(line)
        and len(line.split()) <= MAX_WORDS
        and len(line) <= MAX_CHARS
        and "\n" not in answered.strip()
    )


def calls_it(species: str, *texts: str) -> bool:
    """Whether any of `texts` calls the resident by its kind ("the raccoon")."""
    called = f"the {species.lower()}"
    return bool(species) and any(called in text.lower() for text in texts)


def joined(name: str, rest: str) -> str:
    """Its name and the rest of its line, with no space before a "," or ";"."""
    if not rest:
        return name
    return f"{name}{rest}" if rest.startswith((",", ";")) else f"{name} {rest}"


def says_wrong(rest: str, wrong: str) -> bool:
    """Whether a broken thing's line tells its fault: it shares SAID_WRONG_WORDS of
    its main words, or all if fewer ("with a bent tip", for "its tip is bent")."""
    faults = content_words(wrong)
    shared = content_words(rest) & faults
    return bool(faults) and len(shared) >= min(SAID_WRONG_WORDS, len(faults))


def _after_name(rest: str, name: str) -> str:
    """The rest of a line without the name again, as the model may repeat it,
    perhaps after "found" or "saw"."""
    lowered = name.lower()
    for start in (lowered, f"found {lowered}", f"saw {lowered}"):
        if rest.lower() == start or rest.lower().startswith(f"{start} "):
            return rest[len(start) :].strip()
    return rest
