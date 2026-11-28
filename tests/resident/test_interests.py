from datetime import date, datetime, time, timedelta

import pytest

from hearth import storage
from hearth.resident.interests import (
    DROPPED_AFTER,
    FADING_AFTER,
    HOBBY_NIGHTS,
    HOBBY_WITHIN,
    MAX_INTERESTS,
    MAX_NAME_CHARS,
    Interests,
    ProposedInterest,
    describe,
)

DAY = date(2026, 11, 27)
DAY_TEXTS = [
    "I watched a pale moth circling the lamp for ages.",
    "the old clock in the workshop chimed twice",
]


def night(day):
    return datetime.combine(day, time(23)).astimezone()


@pytest.fixture
def interests(tmp_path):
    conn = storage.connect(tmp_path / "hearth.sqlite3")
    yield Interests(conn, names=["Juniper", "the Keeper"])
    conn.close()


def new(name, evidence="a pale moth circling"):
    return ProposedInterest(name, evidence)


def fed(interest, evidence="a pale moth circling"):
    return ProposedInterest(interest.name, evidence, interest.id)


def feed_on(interests, day, *items):
    return interests.revise(list(items), [], DAY_TEXTS, day, night(day))


# --- New interests ----------------------------------------------------------------


def test_an_interest_its_day_bears_out_is_new_and_curious(interests):
    changes = feed_on(interests, DAY, new("moths"))
    [moths] = changes.new
    assert (moths.name, moths.stage, moths.last_fed, moths.given) == (
        "moths",
        "curious",
        DAY,
        False,
    )
    assert interests.active(DAY) == [moths]


def test_an_interest_without_evidence_from_its_day_is_not_taken(interests):
    assert feed_on(interests, DAY, new("dragons", "breathed fire")).new == ()


@pytest.mark.parametrize("name", ["", "   ", "x" * (MAX_NAME_CHARS + 1)])
def test_empty_and_overlong_names_are_not_taken(interests, name):
    assert feed_on(interests, DAY, new(name)).new == ()


def test_no_more_interests_than_the_cap_and_none_twice(interests):
    names = ["moths", "Moths", "old clocks", "the moon", "herbs", "rain", "kites"]
    changes = feed_on(interests, DAY, *(new(name) for name in names))
    assert [i.name for i in changes.new] == [
        "moths",
        "old clocks",
        "the moon",
        "herbs",
        "rain",
    ]
    assert len(interests.active(DAY)) == MAX_INTERESTS


def test_one_word_may_run_through_at_most_two_interests(interests):
    changes = feed_on(
        interests, DAY, new("old clocks"), new("clock springs"), new("clock faces")
    )
    assert [i.name for i in changes.new] == ["old clocks", "clock springs"]


# --- The ladder -------------------------------------------------------------------


def test_an_interest_fed_on_enough_nights_becomes_a_hobby(interests):
    [moths] = feed_on(interests, DAY, new("moths")).new
    hobbies = []
    for offset in range(1, HOBBY_NIGHTS):
        day = DAY + timedelta(days=offset)
        hobbies += feed_on(interests, day, fed(moths)).hobbies
    assert [i.name for i in hobbies] == ["moths"]  # once, when it became one
    [now] = interests.active(DAY + timedelta(days=HOBBY_NIGHTS - 1))
    assert (now.stage, now.recent_nights) == ("hobby", HOBBY_NIGHTS)
    assert describe(now) == "moths (a hobby)"


def test_feeding_twice_in_one_night_counts_once(interests):
    [moths] = feed_on(interests, DAY, new("moths")).new
    feed_on(interests, DAY, fed(moths), fed(moths))
    [now] = interests.active(DAY)
    assert now.recent_nights == 1


def test_a_hobby_goes_back_to_curious_when_the_nights_that_fed_it_are_long_ago(
    interests,
):
    [moths] = feed_on(interests, DAY, new("moths")).new
    for offset in range(1, HOBBY_NIGHTS):
        feed_on(interests, DAY + timedelta(days=offset), fed(moths))
    later = DAY + HOBBY_WITHIN + timedelta(days=4)
    feed_on(interests, later - timedelta(days=1), fed(moths))
    [now] = interests.active(later)
    assert now.stage == "curious"


def test_an_interest_nothing_feeds_fades_and_then_goes(interests):
    feed_on(interests, DAY, new("moths"))
    [soon] = interests.active(DAY + FADING_AFTER - timedelta(days=1))
    assert soon.stage == "curious"
    [quiet] = interests.active(DAY + FADING_AFTER)
    assert quiet.stage == "fading"
    assert describe(quiet) == "moths (fading)"
    almost = DAY + DROPPED_AFTER - timedelta(days=1)
    assert interests.fade(almost, night(almost)) == []
    gone = DAY + DROPPED_AFTER
    [faded] = interests.fade(gone, night(gone))
    assert faded.name == "moths"
    assert interests.active(gone) == []


def test_an_interest_can_be_let_go_of_by_choice(interests):
    [moths] = feed_on(interests, DAY, new("moths")).new
    tomorrow = DAY + timedelta(days=1)
    changes = interests.revise([], [moths.id], DAY_TEXTS, tomorrow, night(tomorrow))
    assert [i.name for i in changes.let_go] == ["moths"]
    assert interests.active(tomorrow) == []


# --- Interests to start with ------------------------------------------------------


def test_given_interests_are_seeded_once_and_can_fade_like_any_other(interests):
    start = night(DAY)
    assert interests.seed(["the moon", "bottle caps"], start) == [
        "the moon",
        "bottle caps",
    ]
    assert interests.seed(["The Moon"], start) == []
    moon, caps = interests.active(DAY)
    assert (moon.given, moon.last_fed, moon.stage) == (True, None, "curious")
    assert (caps.name, caps.given) == ("bottle caps", True)
    gone = DAY + DROPPED_AFTER
    assert len(interests.fade(gone, night(gone))) == 2
    assert interests.seed(["the moon"], night(gone)) == []  # it let that one go


def test_seeding_stops_at_the_cap(interests):
    names = [f"thing {n}" for n in range(MAX_INTERESTS + 2)]
    assert len(interests.seed(names, night(DAY))) == MAX_INTERESTS
