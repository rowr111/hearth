"""The Memories page's data (see api.memories): what it keeps for good, and what it
remembers most just now, each with how strong it is in a word, and for the owner as
a number too."""

from datetime import timedelta

from api_town import NOW

from hearth.remembering.memory import Memory
from hearth.site.api.memories import memories
from hearth.site.api.shared.page import town_moment


def memory_texts(section):
    """What each memory in a section was, as written."""
    return [
        part["said"]["text"]
        for item in section["items"]
        for part in item["parts"]
        if isinstance(part, dict) and "said" in part
    ]


def test_kept_memories_and_strongest_lately_are_apart_and_looking_changes_nothing(
    conn, after_a_turn
):
    memory = Memory(conn)
    memory.remember(NOW - timedelta(days=60), "garden", "the first snow", 0.6)
    memory.remember(NOW - timedelta(hours=3), "home", "watched the rain", 0.6)
    first_snow = conn.execute(
        "SELECT id FROM memories WHERE text = 'the first snow'"
    ).fetchone()["id"]
    memory.keep(first_snow, NOW - timedelta(days=59))
    before = [tuple(row) for row in conn.execute("SELECT * FROM memories")]
    shown = memories(after_a_turn)
    assert shown["kept"]["heading"] == "Kept for good"
    assert memory_texts(shown["kept"]) == ["the first snow"]
    assert "watched the rain" in memory_texts(shown["strongest"])
    assert "the first snow" not in memory_texts(shown["strongest"])
    assert [tuple(row) for row in conn.execute("SELECT * FROM memories")] == before


def test_a_memory_comes_with_when_how_often_and_a_strong_feeling(conn, after_a_turn):
    moody = Memory(conn, mood=lambda: 0.8)
    for hours in (4, 3, 2):
        moody.remember(NOW - timedelta(hours=hours), "stream", "skipped stones", 0.5)
    Memory(conn).remember(NOW - timedelta(hours=1), "home", "tidied the den", 0.5)
    items = {
        text: item
        for item in memories(after_a_turn)["strongest"]["items"]
        for text in memory_texts({"items": [item]})
    }
    stones = items["skipped stones"]
    assert stones["notes"] == "3 times, cheerful"
    when = {
        "time": town_moment(
            after_a_turn.words, NOW - timedelta(hours=2), after_a_turn.clock
        )
    }
    assert stones["parts"] == [when, ": ", {"said": {"text": "skipped stones"}}]
    assert items["tidied the den"]["notes"] is None


def test_a_faded_memory_shows_how_it_is_half_remembered(conn, after_a_turn):
    memory = Memory(conn)
    long_ago = NOW - timedelta(days=200)
    memory.remember(long_ago, "stream", "skipped a stone", 0.6)  # the stream's first
    memory.remember(long_ago, "stream", "saw a heron <standing> in the reeds", 0.6)
    for (memory_id,) in conn.execute(
        "SELECT id FROM memories WHERE place = 'stream'"
    ).fetchall():
        memory.keep(memory_id, long_ago)
    [heron] = memory.faded(NOW)
    memory.half_remember(heron.id, "a heron, once, by the water")
    kept = memories(after_a_turn)["kept"]
    [shown] = [
        item
        for item in kept["items"]
        if "saw a heron <standing> in the reeds" in memory_texts({"items": [item]})
    ]
    assert shown["gist"] == "(half remembered as: a heron, once, by the water)"


def test_a_memory_s_strength_is_a_word_for_everyone_and_a_number_for_the_owner(
    conn, owner, visitor
):
    memory = Memory(conn)
    for text, strength in (("a heron", 0.9), ("the moss", 0.5), ("a breeze", 0.25)):
        memory.remember(NOW - timedelta(minutes=5), "home", text, strength)
    items = memories(visitor)["strongest"]["items"]
    assert [item["hint"] for item in items] == ["vivid", "clear", "faint"]
    assert [item["strength"] for item in items] == [None, None, None]
    items = memories(owner)["strongest"]["items"]
    assert (items[0]["strength"], items[0]["hint"]) == ("0.90", "vivid")
