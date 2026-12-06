"""Translating what the pages show (see translations), with the small model.

A batch of texts goes in one call, each with a number and the kind of text it is,
and back comes, for each, the language it is in and the text in the pages'
languages that it is not already in, as JSON in a fixed shape. The instructions and
a glossary (the town's words in Japanese, and how Juniper and the Keeper are named)
are the same every time, so they are cached. Juniper's voice in Japanese is fixed
here, so it never drifts: "watashi" for "I", plain endings in its thoughts, diary
and notes, polite ones in its letters, to the Keeper or to a friend, whom it calls
by name with -san; anywhere else, they are just named.

The calls count toward translating's own share of the day's allowance, which keeps
them from crowding out the resident's thinking (see budget).
"""

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from hearth.thinking.answers import list_of, object_schema
from hearth.thinking.budget import Budget
from hearth.thinking.calls import ask
from hearth.thinking.providers.request import Provider, Request, Unreachable
from hearth.toml_files import is_whole

log = logging.getLogger(__name__)

MAX_TOKENS = 8000
# "watashi" (I), and "-san", written as their code points so this file stays plain
# ASCII.
WATASHI = chr(0x79C1)
SAN = chr(0x3055) + chr(0x3093)
# The languages a text can be in, as the translator says: one of the pages', or
# another (such as a letter in German), which is put into both.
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


class ModelTranslator:
    def __init__(self, provider: Provider, budget: Budget, glossary: Glossary) -> None:
        self.provider = provider
        self.budget = budget
        self.system = translator_system_prompt(glossary)

    def translate(
        self, texts: Sequence[tuple[str, str]]
    ) -> dict[str, dict[str, str]] | None:
        model = self.provider.routine_model
        if not self.budget.allows_translating(model):
            return None
        request = Request(
            model=model,
            system=self.system,
            prompt=translator_prompt(texts),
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
                "letters, to the Keeper or to a friend, use polite ones (desu, masu)."
            ),
            (
                f"When Juniper itself speaks of or to the Keeper, it says "
                f"{keeper}{SAN}, and of or to a friend, their name with {SAN}; "
                f"anywhere else, the Keeper is just {keeper}, and a friend just "
                "their name."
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
    an answer that is not the JSON asked for, counts as not translated; a number
    that came back more than once keeps its first whole translation. Each text not
    kept is logged once, with why: it came back with a language left empty, or not
    at all (see _not_kept); and so is a number that is not one of the texts."""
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
    """Log that text `number` of `texts` was not kept, and why: its kind, and as
    much of it as QUOTED_CHARS."""
    text, kind = texts[number - 1]
    log.warning(
        "Translation %d (%s) not kept: %s: %r", number, kind, why, text[:QUOTED_CHARS]
    )
