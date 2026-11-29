"""Translating the pages, with a fake client: these tests never call the real API."""

import json
from datetime import datetime
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from hearth import storage
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.calls import ROUTINE_MODEL
from hearth.thinking.translator import (
    ANSWER_SCHEMA,
    SAN,
    WATASHI,
    ClaudeTranslator,
    Glossary,
    ScriptedTranslator,
    parse_translations,
    translator_prompt,
    translator_system_prompt,
)
from hearth.town.clock import ManualClock

NOW = datetime(2026, 11, 29, 14).astimezone()
GLOSSARY = Glossary(
    resident="Junipaa",
    keeper="Kiipaa",
    terms={"the garden": "niwa", "a rusty key": "kagi"},
)
TEXTS = [
    ("I watered the herbs.", "a line in Juniper's feed"),
    ("Kyou wa ame.", "a letter from the Keeper to Juniper"),
    ("Guten Morgen, Juniper!", "a letter from the Keeper to Juniper"),
]


class FakeMessages:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class FakeClient:
    def __init__(self, reply):
        self.messages = FakeMessages(reply)
        self.beta = SimpleNamespace(messages=self.messages)


def reply(answer, stop_reason="end_turn"):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    usage = SimpleNamespace(
        input_tokens=1000,
        output_tokens=500,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
        iterations=None,
    )
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        model=ROUTINE_MODEL,
        stop_reason=stop_reason,
        usage=usage,
    )


ANSWER = {
    "texts": [
        {"number": 1, "language": "en", "en": "", "ja": "haabu ni mizu o yatta."},
        {"number": 2, "language": "ja", "en": "It is raining today.", "ja": ""},
        {"number": 3, "language": "other", "en": "Good morning!", "ja": "ohayou!"},
    ]
}


@pytest.fixture
def budget(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Budget(conn, ManualClock(NOW), allowance_usd=10.0)
    conn.close()


def translator(budget, answer=ANSWER, stop_reason="end_turn"):
    client = FakeClient(reply(answer, stop_reason))
    return ClaudeTranslator(client, budget, GLOSSARY), client


def test_each_text_comes_back_in_both_languages_its_own_as_it_was(budget):
    translate, _ = translator(budget)
    assert translate.translate(TEXTS) == {
        "I watered the herbs.": {
            "en": "I watered the herbs.",
            "ja": "haabu ni mizu o yatta.",
        },
        "Kyou wa ame.": {"en": "It is raining today.", "ja": "Kyou wa ame."},
        # A text in neither language is put into both.
        "Guten Morgen, Juniper!": {"en": "Good morning!", "ja": "ohayou!"},
    }


def test_the_request_is_the_small_model_with_its_instructions_cached(budget):
    translate, client = translator(budget)
    translate.translate(TEXTS)
    [request] = client.messages.calls
    assert request["model"] == ROUTINE_MODEL
    [system] = request["system"]
    assert system["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert system["text"] == translator_system_prompt(GLOSSARY)
    assert request["output_config"]["format"] == {
        "type": "json_schema",
        "schema": ANSWER_SCHEMA,
    }
    [message] = request["messages"]
    assert json.loads(message["content"])[1] == {
        "number": 2,
        "kind": "a letter from the Keeper to Juniper",
        "text": "Kyou wa ame.",
    }


def test_the_instructions_fix_juniper_s_voice_and_the_town_s_words():
    system = translator_system_prompt(GLOSSARY)
    assert "Juniper is Junipaa in Japanese, and the Keeper is Kiipaa." in system
    assert f'calls itself "{WATASHI}" (watashi)' in system
    assert "letters to the Keeper use polite ones (desu, masu)" in system
    assert f"it says Kiipaa{SAN}; anywhere else, the Keeper is just Kiipaa." in system
    assert "- the garden: niwa\n- a rusty key: kagi" in system
    assert system.isascii() is False  # the Japanese is written as itself


def test_what_it_costs_counts_as_translating(budget):
    translate, _ = translator(budget)
    translate.translate(TEXTS)
    assert budget.translating_today() > 0
    assert budget.translating_today() == budget.spent_today()


def test_nothing_is_sent_once_translating_s_share_is_used(budget):
    budget.record(
        ROUTINE_MODEL, Usage(input_tokens=0, output_tokens=2_000_000), translating=True
    )
    translate, client = translator(budget)
    assert translate.translate(TEXTS) is None
    assert client.messages.calls == []


def test_a_model_that_cannot_be_reached_is_no_fault_of_the_texts(budget):
    down = anthropic.APIConnectionError(
        request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    )
    translate = ClaudeTranslator(FakeClient(down), budget, GLOSSARY)
    assert translate.translate(TEXTS) is None


@pytest.mark.parametrize(
    ("answer", "stop_reason"),
    [(ANSWER, "refusal"), (ANSWER, "max_tokens"), ("not json", "end_turn")],
)
def test_a_refusal_or_an_answer_that_cannot_be_read_fails_every_text(
    budget, answer, stop_reason
):
    translate, _ = translator(budget, answer, stop_reason)
    assert translate.translate(TEXTS) == {}


def test_a_text_left_out_or_left_untranslated_is_not_translated():
    answer = {
        "texts": [
            {"number": 1, "language": "en", "en": "", "ja": "  "},
            {"number": 2, "language": "ja", "en": "It rains.", "ja": ""},
            {"number": 9, "language": "en", "en": "", "ja": "nani?"},
        ]
    }
    assert parse_translations(json.dumps(answer), TEXTS) == {
        "Kyou wa ame.": {"en": "It rains.", "ja": "Kyou wa ame."}
    }


def test_the_texts_go_numbered_with_their_kinds():
    sent = json.loads(translator_prompt(TEXTS[:1]))
    assert sent == [
        {
            "number": 1,
            "kind": "a line in Juniper's feed",
            "text": "I watered the herbs.",
        }
    ]


def test_the_scripted_translator_marks_its_japanese_and_can_refuse_or_be_away():
    scripted = ScriptedTranslator(refuse=frozenset({"Kyou wa ame."}))
    assert scripted.translate(TEXTS[:2]) == {
        "I watered the herbs.": {
            "en": "I watered the herbs.",
            "ja": "[ja] I watered the herbs.",
        }
    }
    assert scripted.asked == [["I watered the herbs.", "Kyou wa ame."]]
    assert ScriptedTranslator(away=True).translate(TEXTS) is None
