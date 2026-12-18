"""Which of its interests a work is about: asking, reading the answer, and matching
it to an interest's name.
"""

from collections.abc import Sequence

from hearth.thinking.answers import NONE, STRING
from hearth.words import one_line

# The answer's field, as each schema has it, and requires.
ABOUT_PROPERTY = {"about": STRING}

# The words an answer may put in front of an interest's name, or leave off it.
ARTICLES = ("the ", "a ", "an ")


def about_ask(interests: Sequence[str]) -> str:
    """The line asking which of `interests`, as shown, a work is about."""
    if not interests:
        return f'As about, answer "{NONE}".'
    return (
        "As about, the name of the one thing you are into that it is about, as "
        f'listed above, without what follows it in brackets, or "{NONE}" if it is '
        "about none of them."
    )


def read_about(value: object) -> str | None:
    """The interest an answer names, without any bracketed part; None for none."""
    if not isinstance(value, str):
        return None
    name = one_line(value.split(" (", 1)[0])
    return None if not name or name.casefold() == NONE else name


def names_it(about: str, name: str) -> bool:
    """Whether `about` is the interest `name`, ignoring case and a leading article."""
    return _plain(about) == _plain(name)


def _plain(name: str) -> str:
    """A name as names_it compares it: one line, casefolded, no leading article."""
    words = one_line(name).casefold()
    for article in ARTICLES:
        if words.startswith(article):
            return words.removeprefix(article)
    return words
