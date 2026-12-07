import random
from datetime import timedelta

from loop_town import MORNING, TOWN, make_loop

from hearth.loop import Loop
from hearth.loop.translating import TRANSLATE_CHARS, TRANSLATE_EVERY
from hearth.remembering.memory import Memory
from hearth.storage import load_state_value, parse_db_time
from hearth.thinking.mind import ScriptedMind
from hearth.thinking.translator import ScriptedTranslator
from hearth.town.clock import ManualClock
from hearth.translations import Translations

# --- Translating what the pages show ----------------------------------------------


def translating_loop(conn, clock, translator):
    """A loop that translates, its translations tracked as at a start (see
    Translations.track)."""
    translations = Translations(conn)
    translations.track()
    return Loop(
        conn,
        TOWN,
        clock,
        ScriptedMind(random.Random(1)),
        translator=translator,
        translations=translations,
    )


class Listening(ScriptedMind):
    """A scripted mind that keeps what it was told, and how it felt, each turn."""

    def decide(self, world, needs):
        self.heard = (world.observe().render(), needs.describe())
        return super().decide(world, needs)


def test_what_the_mind_is_told_each_turn_is_kept_for_the_pages(conn):
    mind = Listening(random.Random(1))
    Loop(
        conn,
        TOWN,
        ManualClock(MORNING),
        mind,
        translator=ScriptedTranslator(),
        translations=Translations(conn),
    ).step()
    told = load_state_value(conn, "told")
    assert (told["observation"], told["feelings"]) == mind.heard
    assert parse_db_time(told["at"]) == MORNING


def test_without_translations_nothing_is_kept_of_what_it_is_told(conn):
    make_loop(conn, ManualClock(MORNING)).step()
    assert load_state_value(conn, "told") is None


def test_what_the_pages_show_is_translated_between_ticks_a_batch_at_a_time(conn):
    clock = ManualClock(MORNING)
    translator = ScriptedTranslator()
    loop = translating_loop(conn, clock, translator)
    loop.step()
    assert len(translator.asked) == 1
    [first] = translator.asked
    assert first
    japanese = Translations(conn).in_language(first, "ja")
    assert japanese == {text: f"[ja] {text}" for text in first}
    # Something new to translate, but not until TRANSLATE_EVERY has gone by, in real
    # time; then only what is new.
    Memory(conn).add_feed(clock.now(), "did", "hummed a tune")
    clock.advance(TRANSLATE_EVERY - timedelta(seconds=1))
    loop.step()
    assert len(translator.asked) == 1
    clock.advance(timedelta(seconds=1))
    loop.step()
    assert len(translator.asked) == 2
    assert "hummed a tune" in translator.asked[1]
    assert not set(translator.asked[1]) & set(first)


def test_nothing_is_counted_as_failing_while_the_translator_is_away(conn):
    clock = ManualClock(MORNING)
    loop = translating_loop(conn, clock, ScriptedTranslator(away=True))
    loop.step()
    assert conn.execute("SELECT COUNT(*) FROM translation_tries").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM translations").fetchone()[0] == 0


def test_a_text_left_out_of_what_came_back_counts_as_failing(conn):
    clock = ManualClock(MORNING)
    # Away at first, so all of the first turn's texts are still waiting.
    loop = translating_loop(conn, clock, ScriptedTranslator(away=True))
    loop.step()
    waiting = [text for text, _ in Translations(conn).waiting(TRANSLATE_CHARS)]
    assert len(waiting) > 1
    loop.translating.translator = ScriptedTranslator(refuse=frozenset({waiting[0]}))
    clock.advance(TRANSLATE_EVERY)
    loop.step()
    tries = dict(conn.execute("SELECT source, tries FROM translation_tries"))
    assert tries == {waiting[0]: 1}


def test_a_batch_that_failed_as_a_whole_is_tried_again_a_text_at_a_time(conn):
    clock = ManualClock(MORNING)
    loop = translating_loop(conn, clock, ScriptedTranslator(away=True))
    loop.step()
    waiting = [text for text, _ in Translations(conn).waiting(TRANSLATE_CHARS)]
    assert len(waiting) > 1
    translator = ScriptedTranslator(refuse=frozenset(waiting))
    loop.translating.translator = translator
    clock.advance(TRANSLATE_EVERY)
    loop.step()
    # No text is blamed for a batch that failed as a whole...
    assert conn.execute("SELECT COUNT(*) FROM translation_tries").fetchone()[0] == 0
    # ...and the next ones go alone, so only one that fails alone is.
    clock.advance(TRANSLATE_EVERY)
    loop.step()
    assert len(translator.asked[-1]) == 1
    tries = [
        tuple(row)
        for row in conn.execute("SELECT source, tries FROM translation_tries")
    ]
    assert tries == [(translator.asked[-1][0], 1)]
