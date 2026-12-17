"""What it did and thought, as the pages show it: its thoughts, feed and diary."""

import sqlite3
from collections.abc import Sequence

from hearth.remembering.memory import FeedEntry, Memory
from hearth.remembering.thoughts import Thought
from hearth.site.api.shared.page import Data, Page, written
from hearth.site.when import real_when
from hearth.site.words import Words
from hearth.town.clock import reflection_day

# Feed lines a page shows, unless it says.
FEED_LIMIT = 40


def thought(page: Page, chosen: Thought) -> Data:
    """A thought, as the pages show it."""
    return {
        "at": page.moment(chosen.at),
        "madeBy": made_by_words(page.words, chosen),
        "where": page.context.town_words.where(chosen.place) or None,
        "considered": written(page.said, chosen.consider),
        "chose": chose_words(page, chosen),
        "because": written(page.said, chosen.because),
    }


def feed_line(page: Page, entry: FeedEntry) -> Data:
    """A line of its feed."""
    return {
        "id": entry.id,
        "at": page.moment(entry.at),
        "kind": entry.kind,
        "kindShown": page.words.say(f"details.kinds.{entry.kind}"),
        "what": written(page.said, entry.text),
    }


def diary_today(page: Page) -> list[object]:
    """Today's diary entries, newest first, with when each was really written."""
    diary, words = page.context.diary, page.words
    if diary is None:
        return []
    return [
        {
            "at": page.moment(entry.at),
            "written": (
                None
                if entry.written is None
                else words.say("days.written", when=real_when(words, entry.written))
            ),
            "said": written(page.said, entry.text),
        }
        for entry in reversed(diary.entries_on(reflection_day(page.now)))
    ]


def made_by_words(words: Words, chosen: Thought) -> str | None:
    """Which rule-following mind made a thought ("autopilot"), or None for a model."""
    if chosen.by_model:
        return None
    return words.say(f"thoughts.made_by.{chosen.made_by}")


def chose_words(page: Page, chosen: Thought) -> str:
    """What a thought chose to do, in a sentence: "Chose to a, b, then c."."""
    town_words, words = page.context.town_words, page.words
    # The town's moves in its words; one it named itself, as translated.
    moves = [page.said.text(town_words.move(move)) for move in chosen.moves]
    return words.say("thoughts.chose", moves=_listed(words, moves))


def _listed(words: Words, moves: Sequence[str]) -> str:
    """The moves it chose, listed in the page's language: "a, b, then c"."""
    if len(moves) <= 1:
        return "".join(moves)
    between = words.say("thoughts.separator")
    return between.join(moves[:-1]) + words.say("thoughts.then") + moves[-1]


def newest_feed(
    conn: sqlite3.Connection, limit: int = FEED_LIMIT, skip: str | None = None
) -> list[FeedEntry]:
    """The newest `limit` lines of its feed, but the newest reading `skip` (the
    Town page says what it is doing under the town)."""
    entries = Memory(conn).recent_feed(limit + 1)[::-1]
    if skip is not None:
        same = next((n for n, e in enumerate(entries) if e.text == skip), None)
        if same is not None:
            entries = entries[:same] + entries[same + 1 :]
    return entries[:limit]
