"""Translating what the pages show (see translations), with the small model.

A batch of texts goes in one call, each with a number and the kind of text it is,
and back comes, for each, the language it is in and the text in the pages'
languages that it is not already in, as JSON in a fixed shape. The instructions and
a glossary (the town's words in Japanese, and how Juniper and the Keeper are named)
are the same every time, so they are cached. Juniper's voice in Japanese is fixed
here, so it never drifts: "watashi" for "I", plain endings in its thoughts, diary
and notes, polite ones in its letters to the Keeper, whom it calls by name with
-san; anywhere else, the Keeper is just named.

The calls count toward translating's own share of the day's allowance, which keeps
them from crowding out the resident's thinking (see budget).
"""

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from hearth.thinking.budget import Budget
from hearth.thinking.calls import ROUTINE_MODEL, Unreachable, ask

log = logging.getLogger(__name__)

MAX_TOKENS = 8000
# "watashi" (I), and "-san", written as their code points so this file stays plain
# ASCII.
WATASHI = chr(0x79C1)
SAN = chr(0x3055) + chr(0x3093)
# The languages a text can be in, as the translator says: one of the pages', or
# another (such as a letter in German), which is put into both.
IN = ("en", "ja", "other")

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "texts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "number": {"type": "integer"},
                    "language": {"type": "string", "enum": list(IN)},
                    "en": {"type": "string"},
                    "ja": {"type": "string"},
                },
                "required": ["number", "language", "en", "ja"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["texts"],
    "additionalProperties": False,
}


@dataclass(frozen=True, slots=True)
class Glossary:
    """The words translations always use: the town's own (English to Japanese),
    and the resident's and the Keeper's names in Japanese."""

    resident: str
    keeper: str
    terms: Mapping[str, str] = field(default_factory=dict)


class Translator(Protocol):
    def translate(
        self, texts: Sequence[tuple[str, str]]
    ) -> dict[str, dict[str, str]] | None:
        """Each of `texts` (as (text, kind)) in every language of the pages, by
        the text, the text itself as its own language's; None if it did not try
        (the allowance, or the model could not be reached), which is no fault of
        the texts. A text missing from what comes back failed."""
        ...


@dataclass
class ScriptedTranslator:
    """A translator for trying things out: every text is English, put into
    Japanese as itself marked "[ja]", unless it is one of `refuse`; and none at all
    while `away`."""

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


class ClaudeTranslator:
    def __init__(
        self, client: anthropic.Anthropic, budget: Budget, glossary: Glossary
    ) -> None:
        self.client = client
        self.budget = budget
        self.system = translator_system_prompt(glossary)

    def translate(
        self, texts: Sequence[tuple[str, str]]
    ) -> dict[str, dict[str, str]] | None:
        if not self.budget.allows_translating(ROUTINE_MODEL):
            return None
        request = {
            "model": ROUTINE_MODEL,
            "max_tokens": MAX_TOKENS,
            "system": [
                {
                    "type": "text",
                    "text": self.system,
                    "cache_control": {"type": "ephemeral", "ttl": "1h"},
                }
            ],
            "messages": [{"role": "user", "content": translator_prompt(texts)}],
            "output_config": {
                "effort": "low",
                "format": {"type": "json_schema", "schema": ANSWER_SCHEMA},
            },
        }
        try:
            answer = ask(
                self.client, self.budget, request, "translate", translating=True
            )
        except Unreachable:
            return None
        if answer is None:
            # Refused, or cut short: every text in it failed this time.
            return {}
        translated = parse_translations(answer, texts)
        log.info("Translated %d of %d texts.", len(translated), len(texts))
        return translated


def translator_system_prompt(glossary: Glossary) -> str:
    """The translator's instructions, with its glossary."""
    terms = "\n".join(
        f"- {english}: {japanese}" for english, japanese in glossary.terms.items()
    )
    keeper = glossary.keeper
    return "\n".join(
        [
            (
                "You translate the pages about Juniper, a raccoon who lives in a "
                "small town of its own, between English and Japanese."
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
                "breaks, numbers and names as they are. Keep the tone: Juniper is a "
                "gentle, curious tinkerer, and its words are its own."
            ),
            "",
            f"Juniper is {glossary.resident} in Japanese, and the Keeper is {keeper}.",
            f'In Japanese, Juniper calls itself "{WATASHI}" (watashi).',
            (
                "Its thoughts, diary, notes and memories use plain endings; its "
                "letters to the Keeper use polite ones (desu, masu)."
            ),
            (
                f"When Juniper itself speaks of or to the Keeper, it says "
                f"{keeper}{SAN}; anywhere else, the Keeper is just {keeper}."
            ),
            "",
            "Use these Japanese words for the town's places, activities and finds:",
            terms,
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
    """What came back, by text: each in English and Japanese, the text itself kept
    as its own language's. A number it does not have, a text left untranslated, or
    an answer that is not the JSON asked for, counts as not translated."""
    try:
        data: Any = json.loads(answer)
        items = data["texts"]
    except json.JSONDecodeError, KeyError, TypeError:
        log.warning("The translations could not be read.")
        return {}
    translated: dict[str, dict[str, str]] = {}
    for item in items if isinstance(items, list) else []:
        number = item.get("number") if isinstance(item, dict) else None
        if not isinstance(number, int) or not 1 <= number <= len(texts):
            continue
        source, _ = texts[number - 1]
        language = item.get("language")
        both = {code: item.get(code) for code in ("en", "ja")}
        if language in both:
            both[language] = source
        if all(isinstance(text, str) and text.strip() for text in both.values()):
            translated[source] = {code: str(text) for code, text in both.items()}
    return translated
