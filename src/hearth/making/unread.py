"""Lines of a painting or tune that could not be read, for the resident to mend."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Unread:
    """A line that could not be read: its number (from 1), what it said, and why."""

    number: int
    line: str
    why: str


def numbered_lines(text: str, most: int) -> tuple[list[tuple[int, str]], list[Unread]]:
    """The non-blank lines of `text`, stripped and numbered from 1, up to line `most`;
    and those past it, as unread."""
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
