"""The diary: plain-text files, one per town day, in diary/<year>/day-0012.txt.

The town's days are numbered, not dated (see clock), and begin at 4 am; each file
sits in a folder for the real year its day fell in. Each entry starts with a heading
line giving the local time it was written in the town, and the real moment, in UTC,
so the files read naturally on their own and the pages can show when it really was.
A line inside an entry that looks like a heading is changed slightly when written, so
entries always read back as they were meant.
"""

import random
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from hearth.remembering.fixation import content_words
from hearth.town.clock import (
    DAY_STARTS_AT,
    TOWN_FIRST_DAY,
    day_of,
    reflection_day,
    reflection_span,
    to_local,
)
from hearth.words import shorten

HEADING = re.compile(
    r"^--- (\d{2}):(\d{2})(?: \(written (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) UTC\))? ---$"
)
FILE_NAME = re.compile(r"day-(\d+)")


@dataclass(frozen=True, slots=True)
class Entry:
    """`at` is when it was written in the town, and `written` the real moment, in
    UTC, if known."""

    at: datetime
    text: str
    written: datetime | None = None


class Diary:
    def __init__(
        self,
        folder: Path,
        real_time: Callable[[datetime], datetime] | None = None,
    ) -> None:
        """`real_time` gives the real moment of a town moment (see clock), for the
        year folder a day's file goes in; without it, the two are the same."""
        self.folder = folder
        self._real_time = real_time

    def write(self, at: datetime, text: str) -> Entry:
        """Add an entry for the moment `at`, and return it as it will read back."""
        local = to_local(at)
        body = "\n".join(
            f"- {line}" if HEADING.match(line) else line
            for line in text.strip().splitlines()
        )
        real = (self._real_time(at) if self._real_time else at).astimezone(UTC)
        real = real.replace(second=0, microsecond=0)
        path = self._path(reflection_day(at))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(
                f"--- {local:%H:%M} (written {real:%Y-%m-%d %H:%M} UTC) ---\n{body}\n\n"
            )
        return Entry(at=local.replace(second=0, microsecond=0), text=body, written=real)

    def entries_on(self, day: date) -> list[Entry]:
        """The entries of one of the town's days (days begin at 4 am)."""
        path = self._found(day)
        if path is None:
            return []
        return _parse(day, path.read_text(encoding="utf-8"))

    def recent(self, limit: int, before: date | None = None) -> list[Entry]:
        """The latest `limit` entries (from days before `before`, if given), oldest
        first."""
        entries: list[Entry] = []
        for day, path in sorted(self._files().items(), reverse=True):
            if before is not None and day >= before:
                continue
            entries = _parse(day, path.read_text(encoding="utf-8")) + entries
            if len(entries) >= limit:
                break
        return entries[-limit:] if limit else []

    def days(self) -> list[date]:
        """Every day that has a diary file, oldest first."""
        return sorted(self._files())

    def has_entries_before(self, day: date) -> bool:
        return any(earlier < day for earlier in self.days())

    def pick_to_reread(
        self, today: date, rng: random.Random, interests: Sequence[str] = ()
    ) -> Entry | None:
        """An older entry to reread: one from this day last year if there is one,
        otherwise one about something it is into (`interests`, by name) if any is,
        otherwise one from a random earlier day. The folder is looked through once."""
        files = self._files()
        earlier = sorted(day for day in files if day < today)
        if not earlier:
            return None

        def entries_of(day: date) -> list[Entry]:
            return _parse(day, files[day].read_text(encoding="utf-8"))

        year_ago = _a_year_before(today)
        if year_ago not in files and interests:
            topics = [content_words(name) for name in interests]
            about = [
                entry
                for day in earlier
                for entry in entries_of(day)
                if any(topic and topic <= content_words(entry.text) for topic in topics)
            ]
            if about:
                return rng.choice(about)
        day = year_ago if year_ago in files else rng.choice(earlier)
        entries = entries_of(day)
        return rng.choice(entries) if entries else None

    def _path(self, day: date) -> Path:
        """Where a day's file goes: in a folder for the real year the day began in."""
        began, _ = reflection_span(day)
        real = self._real_time(began) if self._real_time else began
        return self.folder / f"{to_local(real):%Y}" / f"day-{day_of(day):04d}.txt"

    def _found(self, day: date) -> Path | None:
        """A day's file, wherever it is: where it would be written, or else in
        another year's folder (the town's pace may have changed since)."""
        path = self._path(day)
        if path.exists():
            return path
        return self._files().get(day)

    def _files(self) -> dict[date, Path]:
        """Every day's file, by its day."""
        files = {}
        for path in self.folder.glob("*/day-*.txt"):
            name = FILE_NAME.fullmatch(path.stem)
            if name is not None:
                files[TOWN_FIRST_DAY + timedelta(days=int(name.group(1)) - 1)] = path
        return files


# A first sentence ends at a period, exclamation point or question mark followed by a
# space or the end, or at the Japanese ones, which need no space after them.
_FIRST_SENTENCE = re.compile(
    r"\s*(.+?(?:[.!?](?=\s|$)"
    r"|[\N{IDEOGRAPHIC FULL STOP}\N{FULLWIDTH EXCLAMATION MARK}"
    r"\N{FULLWIDTH QUESTION MARK}]))",
    re.DOTALL,
)

# An excerpt is cut to this many characters too, for writing without spaces, such as
# Japanese, which a count of words cannot shorten.
MAX_EXCERPT_CHARS = 240


def excerpt(text: str, max_words: int = 30) -> str:
    """The first sentence of an entry, cut to `max_words` words if it runs long."""
    first = _FIRST_SENTENCE.match(text)
    return shorten(first.group(1) if first else text, max_words, MAX_EXCERPT_CHARS)


def _a_year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February, in a year without one
        return day.replace(year=day.year - 1, day=28)


def _parse(day: date, text: str) -> list[Entry]:
    entries: list[Entry] = []
    at: datetime | None = None
    written: datetime | None = None
    lines: list[str] = []
    for line in text.splitlines():
        heading = HEADING.match(line)
        if heading:
            if at is not None:
                entries.append(Entry(at, "\n".join(lines).strip(), written))
            hour, minute = int(heading.group(1)), int(heading.group(2))
            written_on = day
            if timedelta(hours=hour, minutes=minute) < DAY_STARTS_AT:
                written_on += timedelta(days=1)  # after midnight, before the day ended
            # The date first, then the time, so it takes that night's UTC offset.
            at = datetime.combine(written_on, time(hour, minute)).astimezone()
            real = heading.group(3)
            written = (
                datetime.strptime(real, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
                if real
                else None
            )
            lines = []
        elif at is not None:
            lines.append(line)
    if at is not None:
        entries.append(Entry(at, "\n".join(lines).strip(), written))
    return entries
