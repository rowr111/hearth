"""Logging to dated files in the data folder.

Logs record what the program did, errors and spending. They must never contain secrets
(such as the API key) or the contents of anyone's letters.
"""

import logging
import sys
from datetime import date, datetime
from pathlib import Path
from typing import TextIO

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class DailyFileHandler(logging.Handler):
    """Writes to logs/YYYY/YYYY-MM-DD.log, moving to a new file when the local date
    changes."""

    def __init__(self, logs_dir: Path) -> None:
        super().__init__()
        self._logs_dir = logs_dir
        self._day: date | None = None
        self._stream: TextIO | None = None

    def emit(self, record: logging.LogRecord) -> None:
        try:
            day = datetime.fromtimestamp(record.created).date()
            if day != self._day or self._stream is None:
                self._stream = self._open(day)
            self._stream.write(self.format(record) + "\n")
            self._stream.flush()
        # A failure to write a log line must never stop the program. This is the same
        # pattern as the standard library's own handlers: report it and carry on.
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def _open(self, day: date) -> TextIO:
        self._close_stream()
        folder = self._logs_dir / f"{day:%Y}"
        folder.mkdir(parents=True, exist_ok=True)
        self._day = day
        return (folder / f"{day:%Y-%m-%d}.log").open("a", encoding="utf-8")

    def _close_stream(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    def close(self) -> None:
        self.acquire()
        try:
            self._close_stream()
        finally:
            self.release()
        super().close()


def setup_logging(logs_dir: Path, level: int = logging.INFO) -> None:
    """Send log messages to the dated log files and to the terminal."""
    formatter = logging.Formatter(LOG_FORMAT)
    file_handler = DailyFileHandler(logs_dir)
    file_handler.setFormatter(formatter)
    terminal = logging.StreamHandler(sys.stderr)
    terminal.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=[file_handler, terminal], force=True)
    # The SDK's HTTP library logs every request; the budget's own line for each API
    # call already says what happened, so only its warnings are kept.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
