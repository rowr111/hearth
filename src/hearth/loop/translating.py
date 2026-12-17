"""Translating what the pages show, in batches between ticks, what the mind is told
and each new diary entry among it."""

from datetime import datetime, timedelta

from hearth.remembering.diary import Entry
from hearth.resident.needs import Needs
from hearth.thinking.translator import Translator
from hearth.town.world import World
from hearth.translations import Translations

# How often at most a batch goes, in real time, and its size in characters.
TRANSLATE_EVERY = timedelta(seconds=30)
TRANSLATE_CHARS = 3000


class Translating:
    def __init__(
        self, translator: Translator | None, translations: Translations | None
    ) -> None:
        """Without both `translator` and `translations`, the pages stay as written."""
        self.translator = translator
        self.translations = translations
        # When a batch last went (real time), and how many to send alone after a
        # whole batch failed, in case one text was the trouble.
        self._translated_at: datetime | None = None
        self._one_at_a_time = 0

    def keep_told(self, at: datetime, world: World, needs: Needs) -> None:
        """Keep what the mind is told at `at`, of `world` and `needs`."""
        if self.translations is None:
            return
        self.translations.keep_told(at, world.observe().render(), needs.describe())

    def queue_diary_entry(self, entry: Entry) -> None:
        """Queue a diary entry to be translated, as it is written."""
        if self.translations is None:
            return
        self.translations.queue_diary([entry])

    def translate_if_due(self, now: datetime) -> None:
        """Send the next batch, at most every TRANSLATE_EVERY (`now` is real time).
        A whole batch that fails is sent again a text at a time, so only a text that
        fails alone counts as failing."""
        if self.translator is None or self.translations is None:
            return
        if (
            self._translated_at is not None
            and now - self._translated_at < TRANSLATE_EVERY
        ):
            return
        self._translated_at = now
        alone = self._one_at_a_time > 0
        waiting = self.translations.waiting(0 if alone else TRANSLATE_CHARS)
        if not waiting:
            return
        if alone:
            self._one_at_a_time -= 1
        translated = self.translator.translate(waiting)
        if translated is None:
            return
        texts = [text for text, _ in waiting]
        if not translated and len(texts) > 1:
            self._one_at_a_time = len(texts)
            return
        self.translations.keep(translated, now)
        failed = [text for text in texts if text not in translated]
        if failed:
            self.translations.failed(failed, now)
