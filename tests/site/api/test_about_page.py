"""The About page's data (see api.about): its questions in order, each with its
answer's paragraphs in parts, a link among them, to who the resident is now; how
one becomes a friend, and how many notes and gifts a friend may leave in any 24
hours of real time; that it looks things up on the web, only where it can; how long a
town day takes here, and where its weather is from, named in the page's language
if the owner has; and the sentence pointing friends to how logging in works; in
each language."""

from dataclasses import replace

import pytest
from api_town import JUNIPER_IN_JAPANESE, NOW, in_japanese, strings

from hearth.config import FriendLimits
from hearth.site.api.about import about
from hearth.town.clock import ManualClock, TownClock

# The questions, in order.
ASKED = [
    "Who is Juniper, and does anyone control it?",
    "Does Juniper change over time?",
    "How can I interact with Juniper?",
    "Safety",
    "Daytime and weather in Juniper's town",
    "What is kept about me?",
]
HOW = {"link": {"href": "/logging-in", "text": "How logging in works"}}
# "Tokyo", in Japanese.
TOKYO = chr(0x6771) + chr(0x4EAC)


def text(parts):
    """A paragraph's parts as it reads, each link as its words."""
    return "".join(
        part if isinstance(part, str) else part["link"]["text"] for part in parts
    )


def answer(shown, first_words):
    """The paragraphs of the answer to the question that begins with `first_words`."""
    return next(
        q["answer"] for q in shown["questions"] if q["question"].startswith(first_words)
    )


def at_pace(context, pace):
    """The context with the town's clock running at `pace`."""
    return replace(context, clock=TownClock.carry_on(ManualClock(NOW), pace))


def test_the_questions_come_in_order_each_with_its_answer_filled_in(town):
    _, owner, visitor = town
    for context in (owner, visitor):
        shown = about(context)
        assert [q["question"] for q in shown["questions"]] == ASKED
        assert shown["updated"].startswith("Updated ")
        assert not [text for text in strings(shown) if "{" in text]
    shown = about(visitor)
    [who] = answer(shown, "Who is")
    assert text(who).startswith("Juniper is a small raccoon who lives on its own")
    # What friends can do is a paragraph of its own, and keeping up a friendship.
    _, _, friendship = answer(shown, "How can I")
    assert text(friendship).startswith("You can increase and maintain your friendship")
    safety, _ = answer(shown, "Safety")
    assert text(safety).startswith("The site aims to keep the content safe")
    assert "discarded" in text(safety)


def test_how_it_changes_links_to_who_it_is_now_and_tells_of_its_needs(town):
    _, _, visitor = town
    grows, needs = answer(about(visitor), "Does Juniper")
    assert {"link": {"href": "/self", "text": "Who Juniper is"}} in grows
    assert text(grows).endswith(
        "Who Juniper is shows who it is now, and how it has changed since it started."
    )
    assert text(needs).endswith("shown by the gauges at the top of the Town page.")


@pytest.mark.parametrize(
    ("limits", "said"),
    [
        (FriendLimits(), "up to 3 notes and leave up to 2 gifts in any 24 hours"),
        (
            FriendLimits(notes=1, gifts=1),
            "up to 1 note and leave up to 1 gift in any 24 hours",
        ),
    ],
)
def test_what_friends_can_do_says_how_many_notes_and_gifts_in_real_time(
    town, limits, said
):
    _, _, visitor = town
    _, friends, _ = answer(about(replace(visitor, friends=limits)), "How can I")
    assert f"{said} of real time (not Juniper's days)" in text(friends)
    # And how one becomes a friend, with no link: the answer on what is kept has the
    # one to how logging in works.
    assert "you need to know the Keeper and ask for an invite link." in text(friends)
    assert HOW not in friends


@pytest.mark.parametrize("searching", [True, False])
def test_safety_says_it_looks_things_up_only_where_it_can_and_what_it_makes(
    town, searching
):
    _, _, visitor = town
    _, *said = [
        text(paragraph)
        for paragraph in answer(about(replace(visitor, searching=searching)), "Safety")
    ]
    search = (
        "Juniper can look a few things up on the web each of its days, read-only, "
        "keeping to topics and pages that suit all ages."
    )
    limits = (
        "Juniper can't send emails, and for now it makes only paintings, writing and "
        "short tunes."
    )
    assert said == ([search, limits] if searching else [limits])


def test_what_is_kept_points_friends_to_how_logging_in_works(town):
    _, owner, visitor = town
    for context in (owner, visitor):
        shown = about(context)
        kept = shown["questions"][-1]
        assert kept["how"] == [
            "For friends who log in, ",
            HOW,
            " says what else is kept, and for how long.",
        ]
        assert all(q["how"] is None for q in shown["questions"][:-1])


@pytest.mark.parametrize(
    ("pace", "day"),
    [
        (8, "3 hours"),
        (24, "1 hour"),
        (7, "3 hours and 26 minutes"),
        (100, "14 minutes"),
        (5000, "1 minute"),
    ],
)
def test_the_town_s_day_is_told_in_real_time_at_its_pace_now(town, pace, day):
    _, _, visitor = town
    [time] = answer(about(at_pace(visitor, pace)), "Daytime")
    assert text(time) == (
        f"The town runs on its own clock: a day there lasts {day} of real time, so "
        "its mornings and nights may not line up with yours."
    )


def test_a_clock_that_is_not_the_town_s_keeps_real_time(town):
    _, _, visitor = town
    assert isinstance(visitor.clock, ManualClock)
    [time] = answer(about(visitor), "Daytime")
    assert "a day there lasts 24 hours of real time" in text(time)


@pytest.mark.parametrize(
    ("weather", "places", "said"),
    [
        (
            True,
            {"en": "Tokyo"},
            ["The town's weather reflects the real-time weather in Tokyo."],
        ),
        (True, {}, ["The town's weather reflects real-time weather."]),
        # Named, but with no weather, it says none.
        (False, {"en": "Tokyo"}, []),
        # Named only in Japanese, the page in English says only that it is real.
        (True, {"ja": TOKYO}, ["The town's weather reflects real-time weather."]),
    ],
)
def test_the_weather_is_said_to_be_real_and_where_from_if_named(
    town, weather, places, said
):
    _, _, visitor = town
    context = replace(visitor, weather=weather, weather_places=places)
    _, *weather_said = answer(about(context), "Daytime")
    assert [text(paragraph) for paragraph in weather_said] == said


@pytest.mark.parametrize(
    ("places", "named"),
    [({"en": "Tokyo", "ja": TOKYO}, TOKYO), ({"en": "Tokyo"}, "Tokyo")],
)
def test_the_page_in_japanese_names_the_place_in_japanese_if_given(town, places, named):
    _, _, visitor = town
    context = replace(in_japanese(visitor), weather=True, weather_places=places)
    [_, weather] = about(context)["questions"][4]["answer"]
    assert named in text(weather)
    assert ("Tokyo" in text(weather)) == (named == "Tokyo")


def test_the_page_in_japanese_is_worded_in_japanese(town):
    _, _, visitor = town
    everything = {"weather": True, "weather_places": {"en": "Tokyo"}, "searching": True}
    english = about(replace(at_pace(visitor, 7), **everything))
    japanese = in_japanese(at_pace(visitor, 7))
    shown = about(replace(japanese, **everything))
    words = japanese.words
    assert not [text for text in strings(shown) if "{" in text]
    assert JUNIPER_IN_JAPANESE in shown["questions"][0]["question"]
    for theirs, ours in zip(shown["questions"], english["questions"], strict=True):
        assert theirs["question"] != ours["question"]
        paragraphs = zip(theirs["answer"], ours["answer"], strict=True)
        assert all(ja != en for ja, en in paragraphs)
    grows, _ = shown["questions"][1]["answer"]
    who_it_is = words.say("menu.self", name=JUNIPER_IN_JAPANESE)
    assert {"link": {"href": "/self", "text": who_it_is}} in grows
    [time, _] = shown["questions"][4]["answer"]
    # "3 hours 26 minutes", in Japanese.
    assert f"3{chr(0x6642)}{chr(0x9593)}26{chr(0x5206)}" in text(time)
    how = {"link": {"href": "/logging-in", "text": words.say("door.how_title")}}
    assert how in shown["questions"][-1]["how"]
