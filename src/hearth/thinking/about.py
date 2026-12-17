"""Which of what the resident is into a work is about, as it says as it makes
something at the desk, the easel or the keyboard (see thinking.pieces,
thinking.painting and thinking.composing): the answer's field (ABOUT_PROPERTY), the
line that asks for it (about_ask), reading the answer (read_about), and whether it
names an interest (names_it). Whether the name is one of the interests it holds is
for where the work is kept to say (see loop.life's interest_named): one that is not
is about none of them."""

from collections.abc import Sequence

from hearth.thinking.answers import STRING
from hearth.words import one_line

# What it answers for a work about none of what it is into.
NONE = "none"

# The answer's field, as each schema has it, and requires.
ABOUT_PROPERTY = {"about": STRING}

# The words an answer may put in front of an interest's name, or leave off it.
ARTICLES = ("the ", "a ", "an ")


def about_ask(interests: Sequence[str]) -> str:
    """The line asking which of what it is into, `interests` (as it was shown
    them), a work is about."""
    if not interests:
        return f'As about, answer "{NONE}".'
    return (
        "As about, the name of the one thing you are into that it is about, as "
        f'listed above, without what follows it in brackets, or "{NONE}" if it is '
        "about none of them."
    )


def read_about(value: object) -> str | None:
    """The name an answer gives for what a work is about, on one line and without
    what follows it in brackets, if it gave that too; or None for none, or for an
    answer that is not a name."""
    if not isinstance(value, str):
        return None
    name = one_line(value.split(" (", 1)[0])
    return None if not name or name.casefold() == NONE else name


def names_it(about: str, name: str) -> bool:
    """Whether what a work is said to be `about` is the interest called `name`: the
    same words, in any case, with or without an article in front ("stepping stones"
    for "the stepping stones")."""
    return _plain(about) == _plain(name)


def _plain(name: str) -> str:
    """A name as names_it compares it: on one line, in lower case, without an
    article in front."""
    words = one_line(name).casefold()
    for article in ARTICLES:
        if words.startswith(article):
            return words.removeprefix(article)
    return words
