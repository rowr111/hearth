"""Translating the pages, with a fake client: these tests never call the real API."""

import json
from datetime import datetime

import anthropic
import httpx2
import pytest
from fakes import PRICES, ROUTINE_MODEL, FakeClient, claude
from fakes import reply as fake_reply

from hearth import storage
from hearth.resident.identity import Identity
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget, Usage
from hearth.thinking.translator import (
    ANSWER_SCHEMA,
    QUOTED_CHARS,
    SAN,
    WATASHI,
    ModelTranslator,
    ScriptedTranslator,
    parse_translations,
    translator_prompt,
    translator_system_prompt,
)
from hearth.town.clock import ManualClock

NOW = datetime(2026, 11, 29, 14).astimezone()
RESIDENT = Identity(
    name="Bramble",
    species="hedgehog",
    keeper="Wren",
    town="Thistledown",
    names={"ja": {"name": "Buranburu", "keeper": "Ren", "town": "Azami"}},
)
TERMS = {"the garden": "niwa", "a rusty key": "kagi"}
TEXTS = [
    ("I watered the herbs.", "a line in {resident}'s feed"),
    ("Kyou wa ame.", "a letter from {owner} to {resident}"),
    ("Guten Morgen, Bramble!", "a letter from {owner} to {resident}"),
]


def reply(answer, stop_reason="end_turn"):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return fake_reply(
        text, ROUTINE_MODEL, stop_reason, thinking=False, output_tokens=500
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
    yield Budget(conn, ManualClock(NOW), allowance_usd=10.0, prices=PRICES)
    conn.close()


def translator(budget, answer=ANSWER, stop_reason="end_turn"):
    client = FakeClient(reply(answer, stop_reason))
    return ModelTranslator(Brain(claude(client), budget), RESIDENT, TERMS), client


def test_each_text_comes_back_in_both_languages_its_own_as_it_was(budget):
    translate, _ = translator(budget)
    assert translate.translate(TEXTS) == {
        "I watered the herbs.": {
            "en": "I watered the herbs.",
            "ja": "haabu ni mizu o yatta.",
        },
        "Kyou wa ame.": {"en": "It is raining today.", "ja": "Kyou wa ame."},
        # A text in neither language is put into both.
        "Guten Morgen, Bramble!": {"en": "Good morning!", "ja": "ohayou!"},
    }


def test_the_request_is_the_small_model_with_its_instructions_cached(budget):
    translate, client = translator(budget)
    translate.translate(TEXTS)
    [request] = client.messages.calls
    assert request["model"] == ROUTINE_MODEL
    [system] = request["system"]
    assert system["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert system["text"] == translator_system_prompt(RESIDENT, TERMS)
    assert request["output_config"]["format"] == {
        "type": "json_schema",
        "schema": ANSWER_SCHEMA,
    }
    [message] = request["messages"]
    # Each kind goes with the names filled in.
    assert json.loads(message["content"])[1] == {
        "number": 2,
        "kind": "a letter from Wren to Bramble",
        "text": "Kyou wa ame.",
    }


def test_the_instructions_take_the_names_from_the_identity_and_fix_its_voice():
    system = translator_system_prompt(RESIDENT, TERMS)
    for said in ("Bramble", "hedgehog", "Buranburu", "Wren", f"Ren{SAN}", "Azami"):
        assert said in system
    for left_out in ("Juniper", "raccoon", "Keeper"):
        assert left_out not in system
    assert f'"{WATASHI}"' in system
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
    # Twice, as it is asked again.
    translate = ModelTranslator(
        Brain(claude(FakeClient(down, down)), budget), RESIDENT, TERMS
    )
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


def test_a_text_left_out_or_left_untranslated_is_not_translated(caplog):
    answer = {
        "texts": [
            {"number": 1, "language": "en", "en": "", "ja": "  "},
            {"number": 2, "language": "ja", "en": "It rains.", "ja": ""},
            {"number": 9, "language": "en", "en": "", "ja": "nani?"},
            # true is not text 1.
            {"number": True, "language": "en", "en": "", "ja": "Haabu ni mizu."},
        ]
    }
    assert parse_translations(json.dumps(answer), TEXTS) == {
        "Kyou wa ame.": {"en": "It rains.", "ja": "Kyou wa ame."}
    }
    # Each is logged, with why: the texts not kept once all have been read.
    assert caplog.messages == [
        "A translation came back numbered 9, which is not one of the texts.",
        "A translation came back numbered True, which is not one of the texts.",
        (
            "Translation 1 (a line in {resident}'s feed) not kept: came back as en "
            "with no ja: 'I watered the herbs.'"
        ),
        (
            "Translation 3 (a letter from {owner} to {resident}) not kept: did not "
            "come back: 'Guten Morgen, Bramble!'"
        ),
    ]


def test_a_text_that_came_back_twice_keeps_its_first_whole_translation(caplog):
    answer = {
        "texts": [
            {"number": 1, "language": "en", "en": "", "ja": "haabu ni mizu."},
            {"number": 1, "language": "en", "en": "", "ja": ""},
            {"number": 2, "language": "ja", "en": "", "ja": ""},
            {"number": 2, "language": "ja", "en": "It rains.", "ja": ""},
            {"number": 2, "language": "ja", "en": "It is raining.", "ja": ""},
            {"number": 3, "language": "other", "en": "", "ja": ""},
        ]
    }
    assert parse_translations(json.dumps(answer), TEXTS) == {
        "I watered the herbs.": {"en": "I watered the herbs.", "ja": "haabu ni mizu."},
        "Kyou wa ame.": {"en": "It rains.", "ja": "Kyou wa ame."},
    }
    # Only the one not kept is said to be not kept.
    assert caplog.messages == [
        (
            "Translation 3 (a letter from {owner} to {resident}) not kept: came back "
            "as other with no en and no ja: 'Guten Morgen, Bramble!'"
        ),
    ]


def test_a_text_not_kept_is_quoted_only_so_far(caplog):
    long = "The kettle sings. " * 10
    answer = {"texts": [{"number": 1, "language": "other", "en": "", "ja": ""}]}
    assert parse_translations(json.dumps(answer), [(long, "a diary entry")]) == {}
    [said] = caplog.messages
    assert said == (
        "Translation 1 (a diary entry) not kept: came back as other with no en and "
        f"no ja: {long[:QUOTED_CHARS]!r}"
    )


def test_the_texts_go_numbered_with_their_kinds():
    sent = json.loads(translator_prompt(TEXTS[:1]))
    assert sent == [
        {
            "number": 1,
            "kind": "a line in {resident}'s feed",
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
