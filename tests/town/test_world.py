import copy
import random
from datetime import datetime, timedelta

import pytest
from fakes import Given

from hearth.town.clock import ManualClock, day_number, day_text
from hearth.town.moves import Activity
from hearth.town.weather import Weather
from hearth.town.world import (
    Observation,
    World,
    WorldError,
    WorldState,
    load_town,
    parse_town,
)


def local(year, month, day, hour, minute=0):
    """An aware moment at this local wall-clock time, so tests pass in any time zone."""
    return datetime(year, month, day, hour, minute).astimezone()


AFTERNOON = local(2026, 11, 27, 14)
NIGHT = local(2026, 11, 27, 23)

# A tiny town with deliberately odd keys, to check they never reach the text.
SMALL = {
    "start": "place_one",
    "places": {
        "place_one": {
            "name": "the meadow",
            "where": "in the meadow",
            "description": "Long grass.",
            "things": ["a gate"],
            "exits": {"place_two": 4},
            "activities": [
                {
                    "label": "lie in the grass",
                    "doing": "lying in the grass",
                    "minutes": 30,
                    "satisfies": {"rest": 0.2},
                },
                {
                    "label": "count stars",
                    "doing": "counting stars",
                    "minutes": 10,
                    "when": ["night"],
                },
            ],
        },
        "place_two": {
            "name": "the shed",
            "where": "in the shed",
            "description": "Dusty.",
            "exits": {"place_one": 4},
            "activities": [
                {"label": "fix the chair", "doing": "fixing the chair", "minutes": 60}
            ],
        },
    },
}


def make_world(start=AFTERNOON):
    clock = ManualClock(start)
    return World(parse_town(SMALL), clock), clock


def offered(world):
    return [move.label for move in world.offered_moves()]


def holding(*conditions):
    """Circumstances where just `conditions` hold."""
    return Given(conditions_now=lambda: frozenset(conditions))


# --- The definition ---------------------------------------------------------------


def test_the_real_town_is_valid():
    town = load_town()
    world = World(town, ManualClock(AFTERNOON))
    assert world.offered_moves()
    assert "go to the path by the stream" not in offered(world)  # not next to home


def test_the_real_town_s_doings_name_no_one():
    # The resident reads them as "You are ...", the pages as "Juniper is ...".
    town = load_town()
    activities = [a for place in town.places.values() for a in place.activities]
    for activity in activities + list(town.anywhere):
        words = set(activity.doing.split())
        assert not words & {"you", "your", "yours", "yourself"}, activity.doing


def test_the_real_town_s_things_each_read_as_one():
    # The resident is told them in one list, "Around you: a, b and c", so a comma
    # inside one would read as two things.
    town = load_town()
    for place in town.places.values():
        for thing in place.things:
            assert "," not in thing, thing


def _broken(change):
    data = copy.deepcopy(SMALL)
    change(data)
    return data


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda d: d.update(start="nowhere"), "'start'"),
        (lambda d: d["places"]["place_one"]["exits"].update(attic=2), "unknown place"),
        (lambda d: d["places"]["place_two"].update(exits={}), "no way back"),
        (
            lambda d: d["places"]["place_two"]["exits"].update(place_one=9),
            "each direction",
        ),
        (
            lambda d: d["places"]["place_one"]["activities"][0].update(
                satisfies={"snacks": 0.5}
            ),
            "is not a need",
        ),
        (
            lambda d: d["places"]["place_one"]["activities"][0].update(
                when=["teatime"]
            ),
            "'when'",
        ),
        (
            lambda d: d["places"]["place_one"]["activities"][0].update(minutes=0),
            "minutes must be",
        ),
        (
            lambda d: d["places"]["place_one"]["activities"][0].update(
                label="go to the shed"
            ),
            "share a label",
        ),
    ],
)
def test_mistakes_in_the_definition_are_reported(change, problem):
    with pytest.raises(WorldError, match=problem):
        parse_town(_broken(change))


# --- Moves on offer ---------------------------------------------------------------


def test_moves_on_offer_depend_on_place_and_time():
    world, _ = make_world(AFTERNOON)
    assert offered(world) == ["go to the shed", "lie in the grass"]
    night_world, _ = make_world(NIGHT)
    assert "count stars" in offered(night_world)


def test_an_activity_runs_for_its_minutes():
    world, clock = make_world()
    events = world.choose(["lie in the grass"])
    assert [event.kind for event in events] == ["started"]
    assert world.offered_moves() == []
    assert not world.idle

    clock.advance(timedelta(minutes=29))
    assert world.update() == []
    clock.advance(timedelta(minutes=1))
    events = world.update()
    assert [(event.kind, event.text) for event in events] == [
        ("finished", "finished lying in the grass")
    ]
    assert world.idle
    assert "lie in the grass" in offered(world)


def test_walking_takes_you_to_the_next_place():
    world, clock = make_world()
    world.choose(["go to the shed"])
    clock.advance(timedelta(minutes=4))
    events = world.update()
    assert [event.text for event in events] == ["arrived in the shed"]
    assert world.place.name == "the shed"
    assert offered(world) == ["go to the meadow", "fix the chair"]


def labels(activities):
    return [activity.label for activity in activities]


def test_what_is_on_offer_at_another_place_at_another_time():
    world, _ = make_world()
    meadow, shed = world.town.places["place_one"], world.town.places["place_two"]
    assert labels(world.activities_on_offer(shed, AFTERNOON)) == ["fix the chair"]
    assert "count stars" not in labels(world.activities_on_offer(meadow, AFTERNOON))
    assert "count stars" in labels(world.activities_on_offer(meadow, NIGHT))
    enough_world = World(
        world.town,
        world.clock,
        circumstances=Given(enough_now=frozenset({"fix the chair"})),
    )
    assert enough_world.activities_on_offer(shed, AFTERNOON) == []


def test_each_walk_lists_what_can_be_done_on_arriving():
    world, _ = make_world()
    observation = world.observe()
    assert observation.moves == ("go to the shed", "lie in the grass")
    assert observation.onward == (("go to the shed", ("fix the chair",)),)
    assert observation.labels == ("go to the shed", "lie in the grass", "fix the chair")
    assert (
        "You could:\n- go to the shed, and then there:\n  - fix the chair\n"
        "- lie in the grass"
    ) in observation.render()


def test_what_is_on_offer_comes_with_what_each_walk_leads_to_from_one_look():
    asked = []

    def conditions():
        asked.append(1)
        return frozenset()

    world = World(
        parse_town(SMALL),
        ManualClock(AFTERNOON),
        circumstances=Given(conditions_now=conditions),
    )
    on_offer = world.on_offer()
    assert len(asked) == 1
    assert labels(on_offer.moves) == ["go to the shed", "lie in the grass"]
    assert {walk: labels(then) for walk, then in on_offer.after.items()} == {
        "go to the shed": ["fix the chair"]
    }


def test_a_shuffled_observation_has_all_of_it_in_a_new_order():
    observation = Observation(
        time="It is afternoon.",
        place="You are in the meadow.",
        things=("a gate", "a stile", "an oak", "a pond", "a bench"),
        paths="From here you can go to the shed or the barn.",
        doing="You are not doing anything just now.",
        outcomes=(),
        moves=(
            "go to the shed",
            "go to the barn",
            "lie in the grass",
            "pick berries",
            "watch the clouds",
        ),
        onward=(
            ("go to the shed", ("fix the chair", "oil the hinge", "sweep up")),
            ("go to the barn", ("feed the hens", "stack the hay")),
        ),
    )
    shuffled = observation.shuffled(random.Random(1))
    assert shuffled.moves != observation.moves
    assert sorted(shuffled.moves) == sorted(observation.moves)
    assert shuffled.things != observation.things
    assert sorted(shuffled.things) == sorted(observation.things)
    assert shuffled.surroundings.startswith("Around you: ")
    # What can follow each walk stays under that walk, in its own new order.
    assert dict(shuffled.onward) != dict(observation.onward)
    assert {walk: sorted(then) for walk, then in shuffled.onward} == {
        walk: sorted(then) for walk, then in observation.onward
    }
    assert sorted(shuffled.labels) == sorted(observation.labels)
    assert (shuffled.time, shuffled.place, shuffled.paths, shuffled.doing) == (
        observation.time,
        observation.place,
        observation.paths,
        observation.doing,
    )


def test_what_can_follow_a_walk_is_judged_at_the_time_of_arriving():
    world, clock = make_world(local(2026, 11, 27, 20, 50))  # night begins at 21:00
    world.choose(["go to the shed"])
    clock.advance(timedelta(minutes=4))
    world.update()  # in the shed at 20:54, four minutes from the meadow
    assert dict(world.observe().onward) == {"go to the meadow": ("lie in the grass",)}
    clock.advance(timedelta(minutes=3))  # it would arrive at 21:01, in the night
    assert dict(world.observe().onward) == {
        "go to the meadow": ("lie in the grass", "count stars")
    }


def test_a_plan_is_kept_up_to_its_first_move_that_will_not_be_possible():
    world, _ = make_world()
    possible = world.possible_plan
    assert possible(["go to the shed", "fix the chair"]) == (
        "go to the shed",
        "fix the chair",
    )
    # Lying in the grass is in the meadow, not the shed, and what came after it was
    # planned around it.
    assert possible(["go to the shed", "lie in the grass", "fix the chair"]) == (
        "go to the shed",
    )
    assert possible(["fix the chair"]) == ("go to the shed", "fix the chair")
    assert possible(["go to the shed", "go to the meadow", "lie in the grass"]) == (
        "go to the shed",
        "go to the meadow",
        "lie in the grass",
    )


def test_an_activity_named_without_its_walk_gets_the_walk_put_in_front():
    world, _ = make_world()
    possible = world.possible_plan
    # As the observation lists it: "go to the shed, and then there: fix the chair".
    # The walk named after it cannot be taken from the shed, so it ends the plan.
    assert possible(["fix the chair", "go to the shed"]) == (
        "go to the shed",
        "fix the chair",
    )
    # Only until the plan walks anywhere: after a walk, an activity in the wrong
    # place still ends the plan.
    assert possible(["go to the shed", "lie in the grass"]) == ("go to the shed",)
    # Kept to three moves, a walk put in front or not.
    assert possible(["fix the chair", "go to the meadow", "lie in the grass"]) == (
        "go to the shed",
        "fix the chair",
        "go to the meadow",
    )


def test_the_shortest_walk_is_put_in_front_when_more_than_one_place_offers_it():
    town = copy.deepcopy(SMALL)
    town["places"]["place_one"]["exits"] = {"place_two": 4, "place_three": 2}
    town["places"]["place_three"] = {
        "name": "the barn",
        "where": "in the barn",
        "description": "Hay.",
        "exits": {"place_one": 2},
        "activities": [
            {"label": "fix the chair", "doing": "fixing the chair", "minutes": 60}
        ],
    }
    world = World(parse_town(town), ManualClock(AFTERNOON))
    assert world.possible_plan(["fix the chair"]) == ("go to the barn", "fix the chair")


def test_a_plan_s_moves_are_judged_at_the_time_each_would_start():
    world, _ = make_world(local(2026, 11, 27, 20, 50))
    # Half an hour lying in the grass brings the night, and the stars (a plan is at
    # most three moves, so the hour of fixing the chair in the shed no longer fits).
    plan = ["lie in the grass", "count stars"]
    assert world.possible_plan(plan) == tuple(plan)
    assert world.possible_plan(["count stars"]) == ()


def test_what_is_true_is_worked_out_once_for_each_look():
    asked = []

    def conditions():
        asked.append(1)  # in hearth, a handful of database queries
        return frozenset()

    world = World(
        parse_town(SMALL),
        ManualClock(AFTERNOON),
        circumstances=Given(conditions_now=conditions),
    )
    world.observe()  # here, and on arriving after each walk
    assert len(asked) == 1
    world.possible_plan(["go to the shed", "fix the chair"])
    assert len(asked) == 2
    world.choose(["fix the chair", "lie in the grass"])  # one refused, one started
    assert len(asked) == 3


def catch_up(world):
    """Every step the world takes to catch up, as the loop takes them."""
    events = []
    while step := world.update():
        events += step
    return events


def test_a_plan_carries_on_after_each_move_one_step_at_a_time():
    world, clock = make_world()
    world.choose(["go to the shed", "fix the chair"])
    clock.advance(timedelta(minutes=4))
    assert [event.kind for event in world.update()] == ["arrived"]
    [started] = world.update()  # the next move waits for the finish to be applied
    assert (started.kind, started.at) == ("started", AFTERNOON + timedelta(minutes=4))
    assert world.update() == []
    clock.advance(timedelta(minutes=60))
    assert [event.kind for event in world.update()] == ["finished"]
    assert world.idle


def test_catching_up_after_a_long_pause():
    world, clock = make_world()
    world.choose(["go to the shed", "fix the chair"])
    clock.advance(timedelta(hours=3))
    events = catch_up(world)
    assert [event.kind for event in events] == ["arrived", "started", "finished"]
    assert events[0].at == AFTERNOON + timedelta(minutes=4)
    assert events[1].at == AFTERNOON + timedelta(minutes=4)
    assert events[2].at == AFTERNOON + timedelta(minutes=64)
    assert world.idle


# --- Choices and refusals ---------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "reason"),
    [
        ("fix the chair", "you can only do that in the shed"),
        ("count stars", "you can only count stars at night"),
        ("go to the meadow", "you are already in the meadow"),
        ("dance a jig", "that is not something you can do right now"),
    ],
)
def test_refusals_give_a_reason(label, reason):
    world, _ = make_world()
    events = world.choose([label])
    assert [(event.kind, event.text) for event in events] == [
        ("refused", f"could not {label}: {reason}")
    ]
    assert world.state.outcomes[0].reason == reason
    assert world.idle


def test_no_path_to_a_place_that_is_not_next_door():
    town = load_town()
    world = World(town, ManualClock(AFTERNOON))
    world.choose(["go to the path by the stream"])
    assert world.state.outcomes[0].reason == (
        "no path leads from here to the path by the stream"
    )


def test_a_refused_move_is_skipped_and_the_next_one_starts():
    world, _ = make_world()
    world.choose(["fix the chair", "lie in the grass"])
    assert [outcome.started for outcome in world.state.outcomes] == [False, True]
    outcomes = world.observe().outcomes
    assert outcomes[0].startswith("fix the chair: not possible")
    assert outcomes[1] == "lie in the grass: started"


def test_a_new_choice_clears_the_old_outcomes():
    world, _ = make_world()
    world.choose(["dance a jig"])
    world.choose(["lie in the grass"])
    assert [outcome.label for outcome in world.state.outcomes] == ["lie in the grass"]


def test_choosing_while_busy_is_a_mistake():
    world, _ = make_world()
    world.choose(["lie in the grass"])
    with pytest.raises(RuntimeError):
        world.choose(["go to the shed"])


@pytest.mark.parametrize("labels", [[], ["a", "b", "c", "d"]])
def test_choosing_none_or_too_many_is_a_mistake(labels):
    world, _ = make_world()
    with pytest.raises(ValueError):
        world.choose(labels)


# --- Observations -----------------------------------------------------------------


def test_the_observation_reads_plainly_and_hides_internal_ids():
    world, _ = make_world()
    text = world.observe().render()
    day = day_text(day_number(AFTERNOON))
    assert f"It is afternoon on {day}, 2:00 pm." in text
    assert "You are in the meadow. Long grass." in text
    assert "Around you: a gate." in text
    assert "From here you can go to the shed (4 minutes)." in text
    assert "- lie in the grass" in text
    assert "place_one" not in text
    assert "place_two" not in text


def test_the_observation_while_busy():
    world, clock = make_world()
    world.choose(["lie in the grass"])
    clock.advance(timedelta(minutes=10))
    observation = world.observe()
    assert observation.doing == "You are lying in the grass, with 20 minutes to go."
    assert observation.moves == ()


def test_walking_reads_naturally_for_every_place():
    town = load_town()
    world = World(town, ManualClock(AFTERNOON))
    world.choose(["go to the garden"])
    assert world.observe().doing.startswith("You are walking to the garden,")

    garden = World(town, ManualClock(AFTERNOON), WorldState(location="garden"))
    garden.choose(["go home"])
    assert garden.observe().doing.startswith("You are walking home,")


def test_activities_can_write_something():
    town = load_town()
    [diary] = [
        a for a in town.places["home"].activities if a.label == "write in the diary"
    ]
    assert diary.writes == "diary"
    workshop = town.places["workshop"].activities
    [easel] = [a for a in workshop if a.label == "paint something"]
    assert easel.writes == "painting"
    [keyboard] = [a for a in workshop if a.label == "make up a tune"]
    assert keyboard.writes == "tune"
    assert all(a.writes is None for a in workshop if a not in (easel, keyboard))


def test_an_unknown_kind_of_writing_is_a_mistake():
    data = _broken(
        lambda d: d["places"]["place_one"]["activities"][0].update(writes="novel")
    )
    with pytest.raises(WorldError, match="'writes'"):
        parse_town(data)


def test_an_activity_needing_a_condition_is_offered_only_while_it_holds():
    town, clock = load_town(), ManualClock(AFTERNOON)
    assert "read the old diary" not in offered(World(town, clock))
    holds = World(town, clock, circumstances=holding("older diary"))
    assert "read the old diary" in offered(holds)


def test_choosing_it_without_the_condition_is_refused_with_a_reason():
    town = load_town()
    world = World(town, ManualClock(AFTERNOON))
    world.choose(["read the old diary"])
    assert world.state.outcomes[0].reason == (
        "there is nothing older in the diary to read yet"
    )


@pytest.mark.parametrize(
    ("field", "value"), [("reads", "newspaper"), ("only_when", "full moon")]
)
def test_unknown_readings_and_conditions_are_mistakes(field, value):
    data = _broken(
        lambda d: d["places"]["place_one"]["activities"][0].update({field: value})
    )
    with pytest.raises(WorldError, match=f"'{field}'"):
        parse_town(data)


def test_the_mailbox_is_checked_only_when_mail_is_waiting():
    town, clock = load_town(), ManualClock(AFTERNOON)
    assert "check the mailbox" not in offered(World(town, clock))
    holds = World(town, clock, circumstances=holding("mail waiting"))
    assert "check the mailbox" in offered(holds)


def test_a_reply_is_offered_only_when_a_letter_waits_for_an_answer():
    town, clock = load_town(), ManualClock(AFTERNOON)
    assert "write a reply" not in offered(World(town, clock))
    holds = World(town, clock, circumstances=holding("letter to answer"))
    assert "write a reply" in offered(holds)


def test_the_noticeboard_moves_need_room_or_something_pinned():
    town, clock = load_town(), ManualClock(AFTERNOON)
    world = World(town, clock, WorldState(location="garden"))
    assert "pin something on the noticeboard" not in offered(world)
    assert "take something down from the noticeboard" not in offered(world)
    holds = holding("room on the board", "something pinned")
    world = World(town, clock, WorldState(location="garden"), holds)
    assert "pin something on the noticeboard" in offered(world)
    assert "take something down from the noticeboard" in offered(world)


def test_an_unknown_removal_is_a_mistake():
    data = _broken(
        lambda d: d["places"]["place_one"]["activities"][0].update(removes="the roof")
    )
    with pytest.raises(WorldError, match="'removes'"):
        parse_town(data)


def test_crafts_and_sleep_are_marked_on_activities():
    town = load_town()
    activities = {a.label: a for p in town.places.values() for a in p.activities}
    assert activities["tinker at the workbench"].skill == "tinkering"
    assert activities["write in the diary"].skill == "writing"
    assert activities["skip stones"].skill is None
    assert activities["sleep"].sleep
    assert not activities["take a nap"].sleep


@pytest.mark.parametrize(("field", "value"), [("skill", "juggling"), ("sleep", "yes")])
def test_unknown_crafts_and_odd_sleep_values_are_mistakes(field, value):
    data = _broken(
        lambda d: d["places"]["place_one"]["activities"][0].update({field: value})
    )
    with pytest.raises(WorldError, match=f"'{field}'"):
        parse_town(data)


# --- Activities possible anywhere, and finds --------------------------------------

KEEP = {
    "label": "keep what you found",
    "doing": "keeping the find",
    "minutes": 2,
    "with_find": "keep",
    "only_when": "holding a find",
}


def anywhere_world(*anywhere, holds=()):
    data = copy.deepcopy(SMALL)
    data["anywhere"] = list(anywhere)
    clock = ManualClock(AFTERNOON)
    return World(parse_town(data), clock, circumstances=holding(*holds)), clock


def test_activities_possible_anywhere_are_offered_in_every_place():
    world, clock = anywhere_world(KEEP, holds=["holding a find"])
    assert "keep what you found" in [m.label for m in world.offered_moves()]
    world.choose(["go to the shed"])
    clock.advance(timedelta(minutes=4))
    world.update()
    assert "keep what you found" in [m.label for m in world.offered_moves()]
    [keep] = world.town.anywhere
    assert keep.with_find == "keep"


def test_activities_possible_anywhere_still_need_their_condition():
    world, _ = anywhere_world(KEEP)
    assert "keep what you found" not in [m.label for m in world.offered_moves()]
    world.choose(["keep what you found"])
    [outcome] = world.state.outcomes
    assert outcome.reason == "you are not holding anything you found"


def test_an_activity_possible_anywhere_cannot_share_a_place_s_label():
    clash = dict(KEEP, label="fix the chair")
    with pytest.raises(WorldError, match="share a label"):
        anywhere_world(clash)


@pytest.mark.parametrize(
    ("field", "value", "problem"),
    [
        ("may_find", 1.5, "'may_find'"),
        ("may_find", True, "'may_find'"),
        ("with_find", "sell", "'with_find'"),
    ],
)
def test_mistakes_in_finding_fields_are_reported(field, value, problem):
    def change(data):
        data["places"]["place_one"]["activities"][0][field] = value

    with pytest.raises(WorldError, match=problem):
        parse_town(_broken(change))


def test_the_real_town_lets_it_find_things_and_decide_what_to_keep():
    town = load_town()
    assert {a.with_find for a in town.anywhere} == {"keep", "leave"}
    exploring = [a for p in town.places.values() for a in p.activities if a.may_find]
    assert exploring
    assert all(0 < a.may_find <= 1 for a in exploring)


def test_the_real_workshop_mends_what_it_found_broken():
    town = load_town()
    workshop = {a.label: a for a in town.places["workshop"].activities}
    shelve = workshop["put what you found on the shelf of half-mended things"]
    assert (shelve.with_find, shelve.only_when) == ("mend", "holding something broken")
    look_over = workshop["look over the half-mended things"]
    # Looking them over keeps its chance of coming across something.
    assert (look_over.reads, look_over.may_find) == ("mending", 0.25)
    assert workshop["tinker at the workbench"].mends
    mending = [a for p in town.places.values() for a in p.activities if a.mends]
    assert [a.label for a in mending] == ["tinker at the workbench"]


def test_the_real_stream_has_the_willow_s_hollow_and_food_is_eaten_there():
    town = load_town()
    stream = town.places["stream"]
    assert "an old willow with a hollow" in stream.things
    activities = {a.label: a for a in stream.activities}
    look = activities["look in the willow's hollow"]
    assert (look.reads, look.only_when) == ("hollow", "a gift in the hollow")
    eat = activities["wash the food in the stream and eat it"]
    assert (eat.with_find, eat.only_when) == ("eat", "holding food")
    assert eat.satisfies["rest"] > 0
    # Food is never kept.
    keep = {a.label: a for a in town.anywhere}["keep what you found"]
    assert keep.only_when == "holding something to keep"


def test_an_activity_that_mends_needs_a_craft_and_a_true_or_false():
    def mends(value, skill=None):
        def change(data):
            activity = data["places"]["place_one"]["activities"][0]
            activity.update(mends=value, **({"skill": skill} if skill else {}))

        return parse_town(_broken(change))

    assert mends(True, "tinkering").places["place_one"].activities[0].mends
    with pytest.raises(WorldError, match="'mends' needs a 'skill'"):
        mends(True)
    with pytest.raises(WorldError, match="'mends' must be true or false"):
        mends("yes", "tinkering")


# --- Activities added since the town was loaded -----------------------------------

WHITTLE = Activity(
    label="practice whittling",
    doing="practicing whittling",
    minutes=30,
    when=frozenset(),
    satisfies={"expression": 0.3},
    skill="whittling",
)


def extras_world():
    extras = {"place_two": (WHITTLE,)}
    clock = ManualClock(AFTERNOON)
    world = World(
        parse_town(SMALL),
        clock,
        circumstances=Given(extras_at=lambda key: extras.get(key, ())),
    )
    return world, clock


def test_an_added_activity_is_on_offer_at_its_place_only():
    world, clock = extras_world()
    assert "practice whittling" not in offered(world)
    world.choose(["go to the shed"])
    clock.advance(timedelta(minutes=4))
    world.update()
    assert "practice whittling" in offered(world)
    [event] = world.choose(["practice whittling"])
    assert (event.kind, event.move) == ("started", WHITTLE)


def test_an_added_activity_chosen_elsewhere_is_refused_with_a_reason():
    world, _ = extras_world()
    world.choose(["practice whittling"])
    assert world.state.outcomes[0].reason == "you can only do that in the shed"


# --- Costs, the outdoors, dawn and the weather --------------------------------------


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda a: a.update(costs={"hunger": 0.1}), "'hunger' is not a need"),
        (lambda a: a.update(costs={"rest": 0.1}), "both ease and cost rest"),
        (lambda a: a.update(costs={"quiet": 2}), "costs quiet must be from 0 to 1"),
        (lambda a: a.update(costs=["rest"]), "'costs' must map"),
        (lambda a: a.update(until_dawn="yes"), "'until_dawn' must be true or false"),
    ],
)
def test_mistakes_in_costs_and_dawn_are_reported(change, problem):
    with pytest.raises(WorldError, match=problem):
        parse_town(_broken(lambda d: change(d["places"]["place_one"]["activities"][0])))


def test_a_place_may_be_outdoors():
    data = _broken(lambda d: d["places"]["place_one"].update(outdoors=True))
    town = parse_town(data)
    assert town.places["place_one"].outdoors
    assert not town.places["place_two"].outdoors
    with pytest.raises(WorldError, match="'outdoors' must be true or false"):
        parse_town(_broken(lambda d: d["places"]["place_one"].update(outdoors=1)))


def test_a_place_may_have_other_places_in_sight():
    data = _broken(lambda d: d["places"]["place_one"].update(in_sight=["place_two"]))
    town = parse_town(data)
    assert town.places["place_one"].in_sight == ("place_two",)
    assert town.places["place_two"].in_sight == ()


@pytest.mark.parametrize(
    "in_sight, problem",
    [
        ("place_two", "'in_sight' must be a list of places"),
        ([""], "'in_sight' must be a list of places"),
        (["nowhere"], "'in_sight' must name other places, not 'nowhere'"),
        (["place_one"], "'in_sight' must name other places, not 'place_one'"),
    ],
)
def test_mistakes_in_what_is_in_sight_are_reported(in_sight, problem):
    with pytest.raises(WorldError, match=problem):
        parse_town(
            _broken(lambda d: d["places"]["place_one"].update(in_sight=in_sight))
        )


def test_the_real_town_has_the_den_and_the_stream_in_sight_of_the_garden_only():
    town = load_town()
    seen = {key: place.in_sight for key, place in town.places.items() if place.in_sight}
    assert seen == {"garden": ("home", "stream")}


def test_the_real_town_has_the_garden_and_stream_outdoors_and_sleep_ends_at_dawn():
    town = load_town()
    assert {key for key, place in town.places.items() if place.outdoors} == {
        "garden",
        "stream",
    }
    [sleep] = [a for a in town.places["home"].activities if a.sleep]
    assert sleep.until_dawn
    [stars] = [
        a for a in town.places["garden"].activities if a.label == "watch the stars"
    ]
    assert (stars.only_when, stars.costs) == ("clear sky", {"rest": 0.04})


def home_at(hour, weather=None):
    town = load_town()
    clock = ManualClock(
        local(2026, 11, 27, hour) if hour >= 12 else local(2026, 11, 28, hour)
    )
    return World(town, clock, circumstances=Given(weather_now=weather)), clock


def test_sleep_ends_at_dawn_when_it_comes_first():
    early, _ = home_at(21)
    early.choose(["sleep"])
    assert early.state.underway.ends_at == local(2026, 11, 28, 5)  # a full 8 hours
    late, _ = home_at(1)
    late.choose(["sleep"])
    assert late.state.underway.ends_at == local(2026, 11, 28, 7, 30)


def test_sleep_ends_at_the_town_s_dawn_whatever_the_weather():
    weather = Weather(AFTERNOON, "clear", 3.0, 5.0, 8.0)
    world, _ = home_at(2, weather)
    world.choose(["sleep"])
    assert world.state.underway.ends_at == local(2026, 11, 28, 7, 30)


def test_a_clear_sky_is_sunny_by_day_and_clear_at_night_in_the_town():
    weather = Weather(AFTERNOON, "clear", 14.0, 5.0, 8.0)
    day, _ = home_at(14, weather)
    night, _ = home_at(23, weather)
    assert day.observe().weather.startswith("Outside it is sunny")
    assert night.observe().weather.startswith("Outside it is clear")


def test_the_weather_is_told_when_it_is_known():
    weather = Weather(AFTERNOON, "rain", 6.0, 10.0, 15.0)
    told, _ = home_at(14, weather)
    assert told.observe().weather == weather.describe()
    assert weather.describe() in told.observe().render()
    untold, _ = home_at(14)
    assert untold.observe().weather == ""


# --- Chores -----------------------------------------------------------------------

OIL = {
    "lasts": 48,
    "warns": 12,
    "low": "The oil is low.",
    "out": "the lamp went out",
    "gone": "The lamp is out.",
    "condition": "lamp lit",
    "refused": "the lamp is out",
}


def chore_town(**chore):
    def change(data):
        data["chores"] = {"lamp": OIL | chore}
        data["places"]["place_one"]["activities"] += [
            {
                "label": "fill the lamp",
                "doing": "filling the lamp",
                "minutes": 5,
                "tends": "lamp",
            },
            {
                "label": "read by the lamp",
                "doing": "reading by the lamp",
                "minutes": 20,
                "only_when": "lamp lit",
            },
        ]

    return parse_town(_broken(change))


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"lasts": "two days"}, "'lasts' must be a number of hours"),
        ({"warns": 0}, "'warns' must be more than 0"),
        ({"warns": 48}, "less than 'lasts'"),
        ({"low": ""}, "'low' must be some text"),
        ({"condition": "mail waiting"}, "is taken"),
        ({"hides_time": "yes"}, "'hides_time'"),
    ],
)
def test_mistakes_in_chores_are_reported(change, problem):
    with pytest.raises(WorldError, match=problem):
        chore_town(**change)


def test_an_activity_can_only_tend_a_chore_that_exists():
    def change(data):
        data["places"]["place_one"]["activities"][0]["tends"] = "lamp"

    with pytest.raises(WorldError, match="'tends' must be one of"):
        parse_town(_broken(change))


def chore_world(states, hour=14):
    town = chore_town()
    clock = ManualClock(local(2026, 11, 27, hour))
    return World(town, clock, circumstances=Given(chore_states=states))


def test_a_chore_s_condition_holds_until_it_runs_out():
    going = chore_world({"lamp": "going"})
    assert "read by the lamp" in offered(going)
    assert "lamp lit" in going.conditions
    out = chore_world({"lamp": "out"})
    assert "read by the lamp" not in offered(out)
    out.choose(["read by the lamp"])
    assert out.state.outcomes[0].reason == "the lamp is out"


def test_without_chore_states_every_chore_counts_as_going():
    world = World(chore_town(), ManualClock(AFTERNOON))
    assert "read by the lamp" in offered(world)
    assert world.observe().notices == ()


def test_the_resident_is_told_when_a_chore_is_low_or_out():
    assert chore_world({"lamp": "low"}).observe().notices == ("The oil is low.",)
    assert chore_world({"lamp": "out"}).observe().notices == ("The lamp is out.",)
    rendered = chore_world({"lamp": "low"}).observe().render()
    assert rendered.index("Around you:") < rendered.index("The oil is low.")


def test_what_else_it_notices_is_asked_for_where_it_is():
    asked = []

    def notices(place):
        asked.append(place)
        return ["A note is tied to the gate."] if place == "place_one" else []

    world = World(
        parse_town(SMALL),
        ManualClock(AFTERNOON),
        circumstances=Given(notices_at=notices),
    )
    assert world.observe().notices == ("A note is tied to the gate.",)
    assert asked == ["place_one"]
    elsewhere = World(
        parse_town(SMALL),
        ManualClock(AFTERNOON),
        WorldState(location="place_two"),
        circumstances=Given(notices_at=notices),
    )
    assert elsewhere.observe().notices == ()


def test_with_the_clock_stopped_it_knows_only_the_day_and_the_part_of_it():
    town = load_town()
    clock = ManualClock(local(2026, 11, 27, 14, 20))
    going = World(town, clock, circumstances=Given(chore_states={"clock": "going"}))
    day = day_text(day_number(clock.now()))
    assert going.observe().time == f"It is afternoon on {day}, 2:20 pm."
    stopped = World(town, clock, circumstances=Given(chore_states={"clock": "out"}))
    assert stopped.observe().time == (
        f"It is afternoon on {day}, but you are not sure of the time."
    )
    assert "The clock on the shelf has stopped." in stopped.observe().notices


def test_on_its_birthday_in_the_town_it_is_told_so_after_the_time():
    town = load_town()
    # Day 366, the first of year 2 (2000 was a leap year: days, not dates).
    clock = ManualClock(local(2000, 12, 31, 9))
    assert day_number(clock.now()) == 366
    world = World(town, clock, circumstances=Given(chore_states={"clock": "going"}))
    assert world.observe().time == (
        "It is morning on day 1 of year 2, 9:00 am. A year ago today you came to "
        "live in the town: it is your birthday here."
    )
    clock.advance(timedelta(days=1))
    assert "birthday" not in world.observe().time


# --- The repetition guard -----------------------------------------------------------


def test_what_feels_stale_is_told():
    world = World(
        parse_town(SMALL),
        ManualClock(AFTERNOON),
        circumstances=Given(stale_now=frozenset({"lie in the grass"})),
    )
    assert world.observe().notices == (
        "After so much lying in the grass yesterday, it feels stale today.",
    )


def test_what_it_has_had_enough_of_is_not_on_offer_and_refused_with_a_reason():
    world = World(
        parse_town(SMALL),
        ManualClock(AFTERNOON),
        circumstances=Given(enough_now=frozenset({"lie in the grass"})),
    )
    assert "lie in the grass" not in offered(world)
    world.choose(["lie in the grass"])
    assert world.state.outcomes[0].reason == (
        "you have had enough of lying in the grass for now"
    )
