"""A line of something the resident made as text that could not be read (see
making.paintings and making.tunes), kept so the resident can be shown it, and
mend it; and the lines of such a text, by number, as both read them."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Unread:
    """A line that could not be read: which line (counting from 1), what it said,
    and why, in a few words."""

    number: int
    line: str
    why: str


def numbered_lines(text: str, most: int) -> tuple[list[tuple[int, str]], list[Unread]]:
    """The lines of `text` with something on them, stripped, each by its number
    (counting from 1), up to line `most`; and those past it, as lines that could not
    be read."""
    lines: list[tuple[int, str]] = []
    past: list[Unread] = []
    for number, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        if number > most:
            past.append(Unread(number, line, f"past the first {most} lines"))
        else:
            lines.append((number, line))
    return lines, past
