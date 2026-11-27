"""The diary: plain-text files, one per day, in diary/YYYY/YYYY-MM-DD.txt.

Each entry starts with a heading line giving the local time it was written, so the
files read naturally on their own. A line inside an entry that looks like a heading
is changed slightly when written, so entries always read back as they were meant.
"""

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from hearth.clock import to_local
from hearth.fixation import content_words

HEADING = re.compile(r"^--- (\d{2}):(\d{2}) ---$")


@dataclass(frozen=True, slots=True)
class Entry:
    at: datetime
    text: str


class Diary:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def write(self, at: datetime, text: str) -> Entry:
        """Add an entry for the moment `at`, and return it as it will read back."""
        local = to_local(at)
        body = "\n".join(
            f"- {line}" if HEADING.match(line) else line
            for line in text.strip().splitlines()
        )
        path = self._path(local.date())
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(f"--- {local:%H:%M} ---\n{body}\n\n")
        return Entry(at=local.replace(second=0, microsecond=0), text=body)

    def entries_on(self, day: date) -> list[Entry]:
        path = self._path(day)
        if not path.is_file():
            return []
        return _parse(day, path.read_text(encoding="utf-8"))

    def recent(self, limit: int, before: date | None = None) -> list[Entry]:
        """The latest `limit` entries (from days before `before`, if given), oldest first."""
        entries: list[Entry] = []
        for path in sorted(self.folder.glob("*/*.txt"), reverse=True):
            try:
                day = date.fromisoformat(path.stem)
            except ValueError:
                continue
            if before is not None and day >= before:
                continue
            entries = _parse(day, path.read_text(encoding="utf-8")) + entries
            if len(entries) >= limit:
                break
        return entries[-limit:] if limit else []

    def days(self) -> list[date]:
        """Every day that has a diary file, oldest first."""
        days = []
        for path in self.folder.glob("*/*.txt"):
            try:
                days.append(date.fromisoformat(path.stem))
            except ValueError:
                continue
        return sorted(days)

    def has_entries_before(self, day: date) -> bool:
        return any(earlier < day for earlier in self.days())

    def pick_to_reread(
        self, today: date, rng: random.Random, interests: Sequence[str] = ()
    ) -> Entry | None:
        """An older entry to reread: one from this day last year if there is one,
        otherwise one about something it is into (`interests`, by name) if any is,
        otherwise one from a random earlier day."""
        earlier = [day for day in self.days() if day < today]
        if not earlier:
            return None
        year_ago = _a_year_before(today)
        if year_ago not in earlier and interests:
            topics = [content_words(name) for name in interests]
            about = [
                entry
                for day in earlier
                for entry in self.entries_on(day)
                if any(topic and topic <= content_words(entry.text) for topic in topics)
            ]
            if about:
                return rng.choice(about)
        day = year_ago if year_ago in earlier else rng.choice(earlier)
        entries = self.entries_on(day)
        return rng.choice(entries) if entries else None

    def _path(self, day: date) -> Path:
        return self.folder / f"{day:%Y}" / f"{day:%Y-%m-%d}.txt"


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
    sentence = " ".join((first.group(1) if first else text).split())
    words = sentence.split()
    if len(words) > max_words:
        sentence = " ".join(words[:max_words]) + "..."
    if len(sentence) > MAX_EXCERPT_CHARS:
        sentence = sentence[:MAX_EXCERPT_CHARS].rstrip() + "..."
    return sentence


def _a_year_before(day: date) -> date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 29 February, in a year without one
        return day.replace(year=day.year - 1, day=28)


def _parse(day: date, text: str) -> list[Entry]:
    entries: list[Entry] = []
    at: datetime | None = None
    lines: list[str] = []
    for line in text.splitlines():
        heading = HEADING.match(line)
        if heading:
            if at is not None:
                entries.append(Entry(at, "\n".join(lines).strip()))
            hour, minute = int(heading.group(1)), int(heading.group(2))
            at = datetime.combine(day, time(hour, minute)).astimezone()
            lines = []
        elif at is not None:
            lines.append(line)
    if at is not None:
        entries.append(Entry(at, "\n".join(lines).strip()))
    return entries
