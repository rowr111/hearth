"""Translating what the pages show, with the small model: a batch of texts in one
call, each back in the pages' languages as JSON. The instructions are the same each
time, so they are cached, and fixing the resident's Japanese voice there keeps it
from drifting. The calls count toward translating's own share of the allowance, so
they never crowd out the resident's thinking.
"""

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from hearth.resident.identity import Identity
from hearth.thinking.answers import list_of, object_schema
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask
from hearth.thinking.prompts import bulleted, town_named
from hearth.thinking.providers.request import Provider, Request, Unreachable
from hearth.toml_files import is_whole

log = logging.getLogger(__name__)

MAX_TOKENS = 8000
# "watashi" (I) and "-san", as code points so this file stays plain ASCII.
WATASHI = chr(0x79C1)
SAN = chr(0x3055) + chr(0x3093)
# A text's language, as the translator says; "other" (a letter in German) gets both.
IN = ("en", "ja", "other")
# How much of a text not kept its warning quotes, in characters.
QUOTED_CHARS = 60

ANSWER_SCHEMA = object_schema(
    {
        "texts": list_of(
            {
                "number": {"type": "integer"},
                "language": {"type": "string", "enum": list(IN)},
                "en": {"type": "string"},
                "ja": {"type": "string"},
            }
        )
    }
)


class Translator(Protocol):
    def translate(
        self, texts: Sequence[tuple[str, str]]
    ) -> dict[str, dict[str, str]] | None:
        """Each (text, kind) of `texts` in the pages' languages, by text. None if it
        did not try, no fault of the texts'; a text missing from the answer failed."""
        ...


@dataclass
class ScriptedTranslator:
    """For trying things out: each text English, its Japanese marked "[ja]", but
    `refuse`; none at all while `away`."""

    refuse: frozenset[str] = frozenset()
    away: bool = False
    asked: list[list[str]] = field(default_factory=list)

    def translate(
        self, texts: Sequence[tuple[str, str]]
    ) -> dict[str, dict[str, str]] | None:
        self.asked.append([text for text, _ in texts])
        if self.away:
            return None
        return {
            text: {"en": text, "ja": f"[ja] {text}"}
            for text, _ in texts
            if text not in self.refuse
        }


class ModelTranslator:
    def __init__(
        self,
        provider: Provider,
        resident: Identity,
        budget: Budget,
        terms: Mapping[str, str],
    ) -> None:
        """`terms` are the town's words, English to Japanese."""
        self.provider = provider
        self.budget = budget
        self.system = translator_system_prompt(resident, terms)
        # What a text's kind names as {resident} and {owner}.
        self.names = {"resident": resident.name, "owner": resident.keeper}

    def translate(
        self, texts: Sequence[tuple[str, str]]
    ) -> dict[str, dict[str, str]] | None:
        model = self.provider.routine_model
        if not self.budget.allows_translating(model):
            return None
        named = [(text, kind.format_map(self.names)) for text, kind in texts]
        request = Request(
            model=model,
            system=self.system,
            prompt=translator_prompt(named),
            max_tokens=MAX_TOKENS,
            effort="low",
            schema=ANSWER_SCHEMA,
            repeated=True,
        )
        try:
            answer = ask(
                self.provider, self.budget, request, "translate", translating=True
            )
        except Unreachable:
            return None
        if answer is None:
            # Refused, or cut short: every text in it failed this time.
            return {}
        translated = parse_translations(answer, named)
        log.info("Translated %d of %d texts.", len(translated), len(texts))
        return translated


def translator_system_prompt(resident: Identity, terms: Mapping[str, str]) -> str:
    """The translator's instructions: names, the Japanese voice, the town's words."""
    name, keeper = resident.name, resident.keeper
    ja = resident.names_in("ja")
    words = dict(terms)
    if resident.town and ja.town:
        words[resident.town] = ja.town
    return "\n".join(
        [
            (
                f"You translate the pages about {name}, a {resident.species} who "
                f"lives in {town_named(resident.town)} of its own, between English "
                "and Japanese."
            ),
            "",
            (
                "You are given numbered texts, each with the kind of text it is. For "
                "each, say the language it is in (en, ja, or other), and give it in "
                "English (en) and in Japanese (ja), leaving empty the one it is "
                "already in. A text in any other language is given in both."
            ),
            "",
            (
                "Translate faithfully: add nothing and leave nothing out. Keep line "
                f"breaks, numbers and names as they are. Keep the tone: {name}'s "
                "words are its own."
            ),
            "",
            f"{name} is {ja.name} in Japanese, and {keeper} is {ja.keeper}.",
            f'In Japanese, {name} calls itself "{WATASHI}" (watashi).',
            (
                "Its thoughts, diary, notes and memories use plain endings; its "
                f"letters, to {keeper} or to a friend, use polite ones (desu, masu)."
            ),
            (
                f"When {name} itself speaks of or to {keeper}, it says "
                f"{ja.keeper}{SAN}, and of or to a friend, their name with {SAN}; "
                f"anywhere else, {keeper} is just {ja.keeper}, and a friend just "
                "their name."
            ),
            *bulleted(
                "Use these Japanese words for the town's places, activities and finds:",
                [f"{english}: {japanese}" for english, japanese in words.items()],
            ),
        ]
    )


def translator_prompt(texts: Sequence[tuple[str, str]]) -> str:
    """The texts to translate, numbered from 1, each with its kind, as JSON."""
    numbered = [
        {"number": number, "kind": kind, "text": text}
        for number, (text, kind) in enumerate(texts, start=1)
    ]
    return json.dumps(numbered, ensure_ascii=False)


def parse_translations(
    answer: str, texts: Sequence[tuple[str, str]]
) -> dict[str, dict[str, str]]:
    """What came back, by text, in English and Japanese, the text itself kept as its
    own language's. A number answered twice keeps its first whole translation; each
    text not kept, and each stray number, is logged with why."""
    try:
        data: Any = json.loads(answer)
        items = data["texts"]
    except json.JSONDecodeError, KeyError, TypeError:
        log.warning("The translations could not be read.")
        return {}
    translated: dict[str, dict[str, str]] = {}
    kept: set[int] = set()
    # Why each text not kept so far was not: what its latest answer lacked.
    why_not: dict[int, str] = {}
    for item in items if isinstance(items, list) else []:
        number = item.get("number") if isinstance(item, dict) else None
        if not is_whole(number) or not 1 <= number <= len(texts):
            log.warning(
                "A translation came back numbered %r, which is not one of the texts.",
                number,
            )
            continue
        if number in kept:
            continue
        source, _ = texts[number - 1]
        language = item.get("language")
        both = {code: item.get(code) for code in ("en", "ja")}
        if language in both:
            both[language] = source
        empty = [
            code
            for code, text in both.items()
            if not (isinstance(text, str) and text.strip())
        ]
        if empty:
            missing = " and no ".join(empty)
            why_not[number] = f"came back as {language} with no {missing}"
            continue
        translated[source] = {code: str(text) for code, text in both.items()}
        kept.add(number)
    for number in range(1, len(texts) + 1):
        if number not in kept:
            _not_kept(texts, number, why_not.get(number, "did not come back"))
    return translated


def _not_kept(texts: Sequence[tuple[str, str]], number: int, why: str) -> None:
    """Log that text `number` was not kept, with why, its kind and its start."""
    text, kind = texts[number - 1]
    log.warning(
        "Translation %d (%s) not kept: %s: %r", number, kind, why, text[:QUOTED_CHARS]
    )
