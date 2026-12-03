"""A line of something the resident made as text that could not be read (see
making.paintings and making.tunes), kept so the resident can be shown it, and
mend it."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Unread:
    """A line that could not be read: which line (counting from 1), what it said,
    and why, in a few words."""

    number: int
    line: str
    why: str
