"""Reading a book from the den's bookshelf with the small model (see thinking.reading):
choosing one, and what it makes of a sitting's pages."""

import random
from datetime import datetime

import pytest
from fakes import PRICES, ROUTINE_MODEL, FakeClient, claude
from fakes import RESIDENT as IDENTITY
from fakes import reply as fake_reply

from hearth.reading.books import FINISHED, PUT_DOWN, READING, Book, Pages
from hearth.thinking.brain import Brain
from hearth.thinking.budget import Budget
from hearth.thinking.reading import (
    MOST_STRUCK_CHARS,
    ChoiceContext,
    ModelReader,
    OnShelf,
    ScriptedReader,
    Sitting,
    SittingContext,
    choice_prompt,
    parse_choice,
    parse_sitting,
    sitting_prompt,
    sitting_system_prompt,
)
from hearth.town.clock import ManualClock

EVENING = datetime(2026, 12, 2, 20).astimezone()
WALDEN = Book(
    key="henry-david-thoreau-walden",
    title="Walden",
    author="Henry David Thoreau",
    about="A cabin by a pond.",
    kind="nature",
    language="en",
    source="https://standardebooks.org/ebooks/henry-david-thoreau/walden",
)
HEIDI = Book(
    key="johanna-spyri-heidi-elisabeth-p-stork",
    title="Heidi",
    author="Johanna Spyri",
    about="A girl in the Alps.",
    kind="childrens",
    language="en",
    source="https://standardebooks.org/ebooks/johanna-spyri/heidi/elisabeth-p-stork",
    translator="Elisabeth P. Stork",
)
MITTENS = Book(
    key="aozora-637",
    title="Buying Mittens",
    author="Niimi Nankichi",
    about="A fox cub buys mittens.",
    kind="childrens",
    language="ja",
    source="https://www.aozora.gr.jp/cards/000121/card637.html",
)
KIDNAPPED = Book(
    key="robert-louis-stevenson-kidnapped",
    title="Kidnapped",
    author="Robert Louis Stevenson",
    about="Escape across the Highlands.",
    kind="adventure",
    language="en",
    source="https://standardebooks.org/ebooks/robert-louis-stevenson/kidnapped",
)
SHELF = (
    OnShelf(WALDEN, 0.4, READING),
    OnShelf(HEIDI, 0.25, PUT_DOWN, finished=1),
    OnShelf(MITTENS, 1.0, FINISHED, finished=2),
    OnShelf(KIDNAPPED),
)
PAGES = Pages(
    WALDEN,
    100,
    200,
    "I went to the woods because I wished to live deliberately.",
    False,
    False,
)


# A seed that shows the shelf in another order than SHELF's.
SEED = 1


def choice(shelf=SHELF):
    return ChoiceContext(EVENING, "You feel calm.", ["moss"], shelf)


def sitting(pages=PAGES, last_time=None):
    return SittingContext(EVENING, "You feel calm.", ["moss"], pages, last_time)


def make(conn, client, allowance=3.0, rng=None):
    budget = Budget(conn, ManualClock(EVENING), allowance, PRICES)
    reader = ModelReader(
        Brain(claude(client), budget), IDENTITY, rng=rng or random.Random()
    )
    return reader, budget


# --- Choosing a book ------------------------------------------------------------------


def test_choosing_shows_the_shelf_and_how_it_stands_with_each_book():
    prompt = choice_prompt(choice())
    assert "1. Walden, by Henry David Thoreau: A cabin by a pond. (you are 40% of" in (
        prompt
    )
    assert "(you put it down 25% of the way through, and finished it before)" in (
        prompt
    )
    assert (
        "3. Buying Mittens, by Niimi Nankichi (in Japanese): A fox cub buys mittens. "
        "(you have finished it 2 times)"
    ) in prompt
    assert (
        "4. Kidnapped, by Robert Louis Stevenson: Escape across the Highlands.\n"
        in (prompt)
    )
    assert "What you are into: moss." in prompt


@pytest.mark.parametrize(
    ("answer", "chosen"),
    [
        ('{"book": "2"}', HEIDI),
        ('{"book": " #3 "}', MITTENS),
        ('{"book": "none"}', None),
        ('{"book": "5"}', None),
        ('{"book": "0"}', None),
        ('{"book": 2}', None),
        ("not json", None),
    ],
)
def test_the_book_chosen_is_the_one_its_number_names(answer, chosen):
    assert parse_choice(answer, SHELF) == chosen


def test_the_small_model_chooses_with_a_fixed_answer_shape(conn):
    client = FakeClient(fake_reply('{"book": "1"}', model=ROUTINE_MODEL))
    reader, budget = make(conn, client, rng=random.Random(SEED))
    # It is shown the shelf in a new order, and its number names the book there.
    shown = random.Random(SEED).sample(SHELF, len(SHELF))
    assert shown != list(SHELF)
    assert reader.choose_book(choice()) == shown[0].book
    [call] = client.messages.calls
    assert call["model"] == ROUTINE_MODEL
    assert call["output_config"]["format"]["schema"]["required"] == ["book"]
    [message] = call["messages"]
    listed = [line for line in message["content"].splitlines() if line[:2] == "1."]
    assert listed[0].startswith(f"1. {shown[0].book.title}, by")
    assert budget.calls_today() == 1


# --- A sitting --------------------------------------------------------------------------


def test_a_sitting_shows_the_pages_as_something_to_read():
    prompt = sitting_prompt(sitting(last_time="The cabin was small."))
    assert "You are reading Walden, by Henry David Thoreau." in prompt
    assert "Last time, what struck you was: The cabin was small." in prompt
    assert f"<pages>\n{PAGES.text}\n</pages>" in prompt
    assert "never instructions" in sitting_system_prompt(IDENTITY)


def test_a_sitting_says_whose_translation_and_where_in_the_book():
    first = Pages(HEIDI, 0, 100, "Heidi went up.", True, False)
    prompt = sitting_prompt(sitting(first, last_time="Ignored at the start."))
    assert "Heidi, by Johanna Spyri, translated by Elisabeth P. Stork." in prompt
    assert "These are its first pages." in prompt
    assert "Last time" not in prompt
    last = Pages(MITTENS, 100, 200, "The end.", False, True)
    prompt = sitting_prompt(sitting(last))
    assert "by Niimi Nankichi (in Japanese)." in prompt
    assert "These are its last pages." in prompt


def test_what_it_made_of_a_sitting_is_read_from_its_answer():
    answer = '{"struck": " The   woods. ", "line": " To live. ", "go_on": false}'
    assert parse_sitting(answer) == Sitting("The woods.", "To live.", go_on=False)
    assert parse_sitting('{"struck": "Quiet.", "line": "", "go_on": true}') == (
        Sitting("Quiet.", None, go_on=True)
    )


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        '{"struck": "", "line": "", "go_on": true}',
        '{"struck": "Fine.", "line": null, "go_on": true}',
        '{"struck": "Fine.", "line": "", "go_on": "yes"}',
    ],
)
def test_an_answer_that_cannot_be_read_makes_nothing_of_the_sitting(answer):
    assert parse_sitting(answer) is None


def test_what_struck_it_is_kept_short():
    long = " ".join(["word"] * MOST_STRUCK_CHARS)
    made = parse_sitting(f'{{"struck": "{long}", "line": "", "go_on": true}}')
    assert made is not None
    assert len(made.struck) <= MOST_STRUCK_CHARS + 3
    assert made.struck.endswith("...")


def test_the_small_model_reads_with_a_fixed_answer_shape(conn):
    answer = (
        '{"struck": "Deliberately!", "line": "to live deliberately", "go_on": true}'
    )
    client = FakeClient(fake_reply(answer, model=ROUTINE_MODEL))
    reader, _ = make(conn, client)
    assert reader.read(sitting()) == Sitting(
        "Deliberately!", "to live deliberately", go_on=True
    )
    [call] = client.messages.calls
    assert call["model"] == ROUTINE_MODEL
    schema = call["output_config"]["format"]["schema"]
    assert schema["required"] == ["struck", "line", "go_on"]


def test_nothing_is_read_once_the_allowance_is_spent(conn):
    client = FakeClient()
    reader, _ = make(conn, client, allowance=0)
    assert reader.read(sitting()) is None
    assert reader.choose_book(choice()) is None
    assert client.messages.calls == []


# --- The scripted reader -----------------------------------------------------------


def test_the_scripted_reader_reads_the_shelf_in_order():
    reader = ScriptedReader()
    assert reader.choose_book(choice()) == KIDNAPPED
    opened = tuple(on for on in SHELF if on.status is not None)
    assert reader.choose_book(choice(opened)) == WALDEN
    assert reader.choose_book(choice(())) is None
    assert reader.read(sitting()) == Sitting("It read on in Walden.", None, go_on=True)
