"""The diary: plain-text files, one per day, in diary/YYYY/YYYY-MM-DD.txt.

Each entry starts with a heading line giving the local time it was written, so the
files read naturally on their own. A line inside an entry that looks like a heading
is changed slightly when written, so entries always read back as they were meant.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from hearth.clock import to_local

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

    def _path(self, day: date) -> Path:
        return self.folder / f"{day:%Y}" / f"{day:%Y-%m-%d}.txt"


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
