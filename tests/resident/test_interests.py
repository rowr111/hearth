from datetime import date, datetime, time, timedelta

import pytest

from hearth import storage
from hearth.resident.interests import (
    DROPPED_AFTER,
    FADED_DROPPED_AFTER,
    FADING_AFTER,
    HOBBY_NIGHTS,
    HOBBY_WITHIN,
    MASTERED_SLOWER,
    MASTERED_WORKS,
    MAX_INTERESTS,
    MAX_NAME_CHARS,
    SPARK_NIGHTS,
    SPARK_WITHIN,
    UNFULFILLING_DROPPED_AFTER,
    Fadings,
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


def test_an_interest_its_day_bears_out_is_new_and_a_spark(interests):
    changes = feed_on(interests, DAY, new("moths"))
    [moths] = changes.new
    assert (moths.name, moths.stage, moths.last_fed, moths.given) == (
        "moths",
        "spark",
        DAY,
        False,
    )
    assert describe(moths) == "moths (a spark)"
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


def test_a_name_written_another_way_is_not_a_new_interest(interests):
    wide_moths = "".join(chr(ord(letter) + 0xFEE0) for letter in "moths")
    curly = f"the Keeper{chr(0x2019)}s clock"
    changes = feed_on(
        interests,
        DAY,
        new("moths"),
        new("the Keeper's clock"),
        new(wide_moths),
        new(curly),
    )
    assert [i.name for i in changes.new] == ["moths", "the Keeper's clock"]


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
    [moths] = feed_on(interests, DAY, new("moths")).new
    last = DAY + timedelta(days=1)
    feed_on(interests, last, fed(moths))
    [soon] = interests.active(last + FADING_AFTER - timedelta(days=1))
    assert soon.stage == "curious"
    [quiet] = interests.active(last + FADING_AFTER)
    assert quiet.stage == "fading"
    assert describe(quiet) == "moths (fading)"
    almost = last + DROPPED_AFTER - timedelta(days=1)
    assert interests.fade(almost, night(almost)) == Fadings()
    gone = last + DROPPED_AFTER
    [faded] = interests.fade(gone, night(gone)).dropped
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
    assert len(interests.fade(gone, night(gone)).dropped) == 2
    assert interests.seed(["the moon"], night(gone)) == []  # it let that one go


def test_quiet_time_counts_from_the_town_day_an_interest_formed_on(interests):
    two_am = datetime(2026, 11, 28, 2).astimezone()  # still the town's 27 November
    interests.seed(["the moon"], two_am)
    [moon] = interests.active(DAY + FADING_AFTER)
    assert moon.stage == "fading"


def test_seeding_stops_at_the_cap(interests):
    names = [f"thing {n}" for n in range(MAX_INTERESTS + 2)]
    assert len(interests.seed(names, night(DAY))) == MAX_INTERESTS


# --- Sparks -------------------------------------------------------------------------


def test_a_spark_fed_again_soon_catches_and_becomes_curious(interests):
    [moths] = feed_on(interests, DAY, new("moths")).new
    later = DAY + SPARK_WITHIN - timedelta(days=1)
    changes = feed_on(interests, later, fed(moths))
    [caught] = changes.caught
    assert (caught.name, caught.stage) == ("moths", "curious")
    assert describe(caught) == "moths"


def test_a_spark_nothing_feeds_again_goes_out(interests):
    feed_on(interests, DAY, new("moths"))
    almost = DAY + SPARK_WITHIN - timedelta(days=1)
    assert interests.fade(almost, night(almost)) == Fadings()
    out = DAY + SPARK_WITHIN
    fadings = interests.fade(out, night(out))
    assert [i.name for i in fadings.went_out] == ["moths"]
    assert fadings.dropped == ()
    assert interests.active(out) == []


def test_a_spark_fed_again_too_late_has_already_gone_out(interests):
    [moths] = feed_on(interests, DAY, new("moths")).new
    late = DAY + SPARK_WITHIN
    interests.fade(late, night(late))
    assert feed_on(interests, late, fed(moths)).caught == ()


def test_a_spark_fed_again_only_after_a_few_days_goes_out_all_the_same(interests):
    [spark] = feed_on(interests, DAY, new("moths")).new
    third = DAY + SPARK_WITHIN
    feed_on(interests, third, fed(spark))  # fed again, but too late to catch
    # As the loop does: the night's feeding first, then the fading.
    went_out = interests.fade(third, night(third)).went_out
    assert [interest.name for interest in went_out] == ["moths"]


def test_each_rung_needs_more_nights_than_the_last():
    assert 1 < SPARK_NIGHTS < HOBBY_NIGHTS
    assert SPARK_WITHIN < HOBBY_WITHIN


# --- What feeds it stops lifting it ----------------------------------------------


def feed_with(interests, interest, day, lift, activity="tinker at the workbench"):
    item = ProposedInterest(
        interest.name, "a pale moth circling", interest.id, activity
    )
    return interests.revise(
        [item], [], DAY_TEXTS, day, night(day), lifts={activity: lift}
    )


def caught(interests, name="moths"):
    """An interest that has caught, fed on DAY and the day after."""
    [interest] = feed_on(interests, DAY, new(name)).new
    feed_on(interests, DAY + timedelta(days=1), fed(interest))
    return interest


def test_an_interest_its_activities_stop_lifting_is_unfulfilling(interests):
    moths = caught(interests)
    turned = []
    for offset, lift in [(2, 0.05), (3, -0.02), (4, -0.04), (5, 0.01)]:
        day = DAY + timedelta(days=offset)
        turned += feed_with(interests, moths, day, lift).unfulfilling
    [now] = interests.active(DAY + timedelta(days=5))
    assert [i.name for i in turned] == ["moths"]
    assert now.unfulfilling
    assert describe(now) == "moths (no longer lifting you)"


def test_an_unfulfilling_interest_counts_only_feeds_that_lifted_it_and_fades_sooner(
    interests,
):
    moths = caught(interests)
    for offset, lift in [(2, 0.03), (3, -0.02), (4, -0.03), (5, -0.01)]:
        feed_with(interests, moths, DAY + timedelta(days=offset), lift)
    lifted_last = DAY + timedelta(days=2)
    [now] = interests.active(DAY + timedelta(days=5))
    assert now.last_fed == lifted_last
    assert now.stage == "fading"  # 3 days since the last feed that lifted it
    almost = lifted_last + UNFULFILLING_DROPPED_AFTER - timedelta(days=1)
    assert interests.fade(almost, night(almost)) == Fadings()
    gone = lifted_last + UNFULFILLING_DROPPED_AFTER
    assert [i.name for i in interests.fade(gone, night(gone)).dropped] == ["moths"]


def test_an_interest_turning_unfulfilling_still_counts_the_feeds_before(interests):
    moths = caught(interests)
    for offset in range(2, 16):  # fed every night, by nothing measured
        feed_on(interests, DAY + timedelta(days=offset), fed(moths))
    for offset in (16, 17, 18):  # then by an activity that did not lift it
        feed_with(interests, moths, DAY + timedelta(days=offset), -0.02)
    turned = DAY + timedelta(days=18)
    # Formed long ago, but fed until three nights ago: not dropped tonight.
    assert interests.fade(turned, night(turned)) == Fadings()
    [now] = interests.active(turned)
    assert (now.unfulfilling, now.last_fed) == (True, DAY + timedelta(days=15))


def test_feeds_no_activity_made_are_not_measured(interests):
    moths = caught(interests)
    for offset in range(2, 6):
        feed_with(interests, moths, DAY + timedelta(days=offset), -0.05, "skip stones")
    unmeasured = ProposedInterest("moths", "a pale moth circling", moths.id, "dance")
    day = DAY + timedelta(days=6)
    interests.revise([unmeasured], [], DAY_TEXTS, day, night(day), lifts={})
    [now] = interests.active(day)
    assert now.unfulfilling  # the measured feeds, not the unmeasured one
    fresh = caught(interests, "old clocks")
    for offset in range(2, 6):
        day = DAY + timedelta(days=offset)
        interests.revise([fed(fresh)], [], DAY_TEXTS, day, night(day))
    [_, clocks] = interests.active(day)
    assert not clocks.unfulfilling


# --- Tired for days -----------------------------------------------------------------


def test_tired_it_keeps_up_only_a_few_and_sets_the_weakest_fading(interests):
    strong = caught(interests, "moths")
    for offset in range(2, 4):
        feed_on(interests, DAY + timedelta(days=offset), fed(strong))
    caught(interests, "old clocks")
    caught(interests, "kites")
    day = DAY + timedelta(days=4)
    feed_on(interests, day, new("the moon"))
    faded = interests.hold_to(2, day)
    assert [i.name for i in faded] == ["the moon", "old clocks"]
    stages = {i.name: (i.stage, i.faded_on) for i in interests.active(day)}
    assert stages["moths"] == ("curious", None)
    assert stages["the moon"] == ("fading", day)
    assert interests.hold_to(2, day) == []


def test_while_tired_no_new_interest_takes_it_past_the_cap(interests):
    caught(interests, "moths")
    caught(interests, "old clocks")
    day = DAY + timedelta(days=2)
    changes = interests.revise([new("kites")], [], DAY_TEXTS, day, night(day), cap=2)
    assert changes.new == ()


def test_an_interest_set_fading_comes_back_when_fed_or_goes_if_not(interests):
    moths = caught(interests, "moths")
    clocks = caught(interests, "old clocks")
    day = DAY + timedelta(days=2)
    interests.hold_to(0, day)
    feed_on(interests, day + timedelta(days=1), fed(moths))
    back = {i.name: i for i in interests.active(day + timedelta(days=1))}
    assert (back["moths"].stage, back["moths"].faded_on) == ("curious", None)
    assert back["old clocks"].stage == "fading"
    gone = day + FADED_DROPPED_AFTER
    assert [i.name for i in interests.fade(gone, night(gone)).dropped] == [clocks.name]


# --- Mastered ---------------------------------------------------------------------


def hobby(interests, name="moths"):
    """An interest that has become a hobby, fed on DAY and each night after until it
    did; and the day it did."""
    [interest] = feed_on(interests, DAY, new(name)).new
    for offset in range(1, HOBBY_NIGHTS):
        feed_on(interests, DAY + timedelta(days=offset), fed(interest))
    return interest, DAY + timedelta(days=HOBBY_NIGHTS - 1)


def works_out(count):
    return lambda interest_id: count


def test_a_hobby_with_enough_works_gone_out_is_mastered(interests):
    _, day = hobby(interests)
    assert interests.master(day, night(day), works_out(MASTERED_WORKS - 1)) == []
    [mastered] = interests.master(day, night(day), works_out(MASTERED_WORKS))
    assert (mastered.name, mastered.stage, mastered.mastered) == (
        "moths",
        "mastered",
        True,
    )
    assert describe(mastered) == "moths (mastered)"
    # Mastered once, it is not mastered again.
    assert interests.master(day, night(day), works_out(MASTERED_WORKS)) == []


def test_only_a_hobby_is_mastered(interests):
    caught(interests)
    day = DAY + timedelta(days=1)
    assert interests.master(day, night(day), works_out(10)) == []


def test_a_mastered_interest_fades_and_goes_more_slowly(interests):
    _, day = hobby(interests)
    interests.master(day, night(day), works_out(MASTERED_WORKS))
    [still] = interests.active(day + FADING_AFTER)
    assert still.stage == "mastered"
    [quiet] = interests.active(day + FADING_AFTER * MASTERED_SLOWER)
    assert quiet.stage == "fading"
    assert quiet.mastered
    assert describe(quiet) == "moths (mastered, fading)"
    later = day + DROPPED_AFTER
    assert interests.fade(later, night(later)) == Fadings()
    gone = day + DROPPED_AFTER * MASTERED_SLOWER
    assert [i.name for i in interests.fade(gone, night(gone)).dropped] == ["moths"]


def test_a_mastered_interest_fed_again_while_fading_is_mastered_again_at_once(
    interests,
):
    moths, day = hobby(interests)
    interests.master(day, night(day), works_out(MASTERED_WORKS))
    fading = day + FADING_AFTER * MASTERED_SLOWER
    feed_on(interests, fading, fed(moths))
    [back] = interests.active(fading)
    assert (back.stage, back.mastered) == ("mastered", True)


def test_tired_it_sets_a_mastered_interest_fading_last(interests):
    [moths, clocks] = feed_on(interests, DAY, new("moths"), new("old clocks")).new
    for offset in range(1, HOBBY_NIGHTS):
        feed_on(interests, DAY + timedelta(days=offset), fed(moths), fed(clocks))
    day = DAY + timedelta(days=HOBBY_NIGHTS - 1)
    about_moths = {moths.id: MASTERED_WORKS}
    interests.master(day, night(day), lambda i: about_moths.get(i, 0))
    # Old clocks goes on being fed, on more nights than moths, which it has mastered.
    for offset in range(HOBBY_NIGHTS, HOBBY_NIGHTS + 2):
        feed_on(interests, DAY + timedelta(days=offset), fed(clocks))
    later = DAY + timedelta(days=HOBBY_NIGHTS + 1)
    assert [i.name for i in interests.hold_to(1, later)] == ["old clocks"]


def test_a_mastered_interest_let_go_is_remembered_as_mastered(interests):
    _, day = hobby(interests)
    interests.master(day, night(day), works_out(MASTERED_WORKS))
    caught(interests, "old clocks")
    gone = day + DROPPED_AFTER * MASTERED_SLOWER
    interests.fade(gone, night(gone))
    former = {i.name: i.mastered for i in interests.former(5)}
    assert former == {"moths": True, "old clocks": False}
