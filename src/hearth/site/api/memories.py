"""The Memories page: what it keeps for good, and what it remembers most just now,
each with how strong it is in a word ("vivid"), and for the owner as a number too.
Looking does not count as recalling."""

import sqlite3
from datetime import datetime

from hearth.remembering.memory import Memory, StoredMemory, feeling
from hearth.site.api.shared import Data, listed, page, town_moment, written
from hearth.site.context import PageContext
from hearth.site.translated import Translated

KEPT_SHOWN = 20
RECENT_SHOWN = 10
# How strong a memory is, in a word: vivid from VIVID, clear from CLEAR, faint below.
VIVID = 0.7
CLEAR = 0.4


def memories(context: PageContext) -> Data:
    """The Memories page (see the top), and when this was made. Looking does not
    count as recalling."""
    return page(context, _memories)


def vividness(memory: StoredMemory) -> str:
    """How strong a memory is, in a word: "vivid", "clear" or "faint"."""
    if memory.strength >= VIVID:
        return "vivid"
    if memory.strength >= CLEAR:
        return "clear"
    return "faint"


def _memories(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    words, memory = context.words, Memory(conn)
    kept = memory.strongest(now, KEPT_SHOWN, kept=True)
    recent = memory.strongest(now, RECENT_SHOWN)
    return {
        "kept": listed(
            words.say("memories.kept"),
            [_memory(context, said, m) for m in kept],
            words.say("memories.nothing_kept"),
        ),
        "strongest": listed(
            words.say("memories.strongest"),
            [_memory(context, said, m) for m in recent],
            words.say("memories.no_memories"),
        ),
    }


def _memory(context: PageContext, said: Translated, memory: StoredMemory) -> Data:
    """A memory at the last time it happened, how strong it is, with how often it
    has happened and how it felt, if strongly, and the few words it is half
    remembered as, if it is."""
    words = context.words
    notes = (
        [words.say("memories.times", count=memory.times)] if memory.times > 1 else []
    )
    felt = feeling(memory.mood)
    if felt is not None:
        notes.append(words.say(f"memories.felt.{felt}"))
    when = {"time": town_moment(words, memory.at, context.clock)}
    return {
        # How strong it is, as a soft hint; the number itself is the owner's alone.
        "hint": words.say(f"memories.{vividness(memory)}"),
        "strength": None if context.visitor else f"{memory.strength:.2f}",
        "parts": words.parts(
            "memories.item", when=when, text={"said": written(said, memory.text)}
        ),
        "notes": words.say("memories.separator").join(notes) or None,
        "gist": (
            words.say("memories.half_remembered", gist=said.text(memory.gist))
            if memory.gist
            else None
        ),
    }
