import random
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from hearth.mail.board import Board
from hearth.mail.letters import Letters
from hearth.mail.people import KEEPER, People
from hearth.records import Records
from hearth.remembering.fixation import name_word
from hearth.remembering.keys import letter_key, place_key
from hearth.remembering.knowledge import (
    LETTER_CHARS,
    MOST_CHARS,
    MOST_THINGS,
    Knowledge,
    Moment,
    Thing,
    handed_over,
    relevant,
)
from hearth.resident.practice import Practice
from hearth.resident.settled import ProposedStatement, Settled
from hearth.resident.views import ProposedView, Views
from hearth.town.clock import reflection_day
from hearth.town.finds import Find, Finds
from hearth.town.world import parse_town

NOW = datetime(2026, 11, 27, 14).astimezone()
FRIEND = "friend"

TOWN = parse_town(
    {
        "start": "home",
        "places": {
            "home": {
                "name": "home",
                "where": "at home",
                "description": "A snug den under an oak.",
                "exits": {"stream": 5},
                "activities": [
                    {"label": "take a nap", "doing": "napping", "minutes": 30}
                ],
            },
            "stream": {
                "name": "the path by the stream",
                "where": "on the path by the stream",
                "description": "Cold water over flat stones, and reeds.",
                "exits": {"home": 5},
                "activities": [
                    {
                        "label": "tinker by the water",
                        "doing": "tinkering by the water",
                        "minutes": 30,
                        "skill": "tinkering",
                    }
                ],
            },
        },
    }
)

KEY = Find("a rusty key", "stream", "object", "a rusty key half buried in the mud")


def knowing(conn, kept=(), practiced=()):
    """What it knows, having kept `kept` (found at the stream a day ago) and practiced
    `practiced`."""
    finds = Finds(conn, kept)
    for _ in kept:
        finds.come_across("stream", NOW - timedelta(days=1), random.Random(0))
        finds.keep_held(NOW - timedelta(days=1))
    practice = Practice(conn)
    for craft in practiced:
        practice.go(craft, NOW - timedelta(hours=2))
    letters, board = Letters(conn), Board(conn)
    knowledge = Knowledge(
        TOWN,
        Records(finds=finds, letters=letters, board=board, practice=practice),
        "the Keeper",
        names=("Juniper", "the Keeper"),
    )
    return knowledge, letters, board


def read(letters, person, text, days_ago=2):
    note = letters.leave(person, NOW - timedelta(days=days_ago), text)
    letters.mark_read([note], NOW - timedelta(days=days_ago, hours=-1))
    return note


# --- What it knows ------------------------------------------------------------------


def test_a_kept_find_is_known_with_when_and_where_it_was_found(conn):
    knowledge, _, _ = knowing(conn, kept=[KEY])
    [found] = [t for t in knowledge.things(NOW) if t.key.startswith("find:")]
    assert found.text == (
        "a rusty key, which you found yesterday on the path by the stream and kept"
    )
    assert place_key("stream") in found.links


def test_a_made_up_find_is_known_by_how_coming_across_it_read(conn):
    knowledge, _, _ = knowing(conn)
    finds = knowledge.records.finds
    feather = Find("a blue feather", "stream", "object", "a blue feather in the reeds")
    finds.record(feather, NOW - timedelta(hours=2), made_up=True)
    finds.keep_held(NOW - timedelta(hours=1))
    [found] = [t for t in knowledge.things(NOW) if t.key.startswith("find:")]
    assert found.text.startswith("a blue feather, which you found")
    assert "reed" in found.words  # from how it read, kept with it


def test_a_place_is_linked_to_the_crafts_practiced_there_and_back(conn):
    knowledge, _, _ = knowing(conn, practiced=["tinkering"])
    things = {thing.key: thing for thing in knowledge.things(NOW)}
    assert things[place_key("stream")].text == (
        "the path by the stream: Cold water over flat stones, and reeds."
    )
    assert "craft:tinkering" in things[place_key("stream")].links
    assert place_key("stream") in things["craft:tinkering"].links
    assert things["craft:tinkering"].text.startswith("tinkering: ")


def test_people_and_their_notes_and_its_replies_are_known_but_not_unread_notes(conn):
    knowledge, letters, _ = knowing(conn)
    note = read(letters, KEEPER, "How are the reeds by the stream?")
    reply = letters.reply([note], NOW - timedelta(days=1), "The reeds are tall now.")
    letters.leave(KEEPER, NOW - timedelta(hours=1), "Not read yet.")
    things = {thing.key: thing for thing in knowledge.things(NOW)}
    assert things["person:keeper"].text == (
        "the Keeper, who writes to you: their one note came 2 days ago and you "
        "last wrote back yesterday"
    )
    assert things[letter_key(note.id)].text == (
        'a note from the Keeper, 2 days ago: "How are the reeds by the stream?"'
    )
    assert things[letter_key(reply.id)].text == (
        'what you wrote back to the Keeper, yesterday: "The reeds are tall now."'
    )
    assert letter_key(note.id) in things[letter_key(reply.id)].links
    assert not any("Not read yet" in thing.text for thing in things.values())


def test_a_friend_is_known_by_their_username_and_how_much_they_have_written(conn):
    knowledge, letters, _ = knowing(conn)
    people = People(conn)
    knowledge.records = replace(knowledge.records, people=people)
    mossy = people.add("Mossy", NOW - timedelta(days=40))
    read(letters, mossy.id, "Hello from Mossy!", days_ago=30)
    read(letters, mossy.id, "The reeds again.", days_ago=3)
    note = read(letters, mossy.id, "And again.", days_ago=1)
    letters.leave(mossy.id, NOW - timedelta(hours=1), "Not read yet.")
    things = {thing.key: thing for thing in knowledge.things(NOW)}
    assert things[f"person:{mossy.id}"].text == (
        "Mossy, who writes to you: the first of their 3 notes came 30 days ago, "
        "the latest yesterday"
    )
    assert things[letter_key(note.id)].text == (
        'a note from Mossy, yesterday: "And again."'
    )


def test_notes_that_all_came_the_same_day_are_counted_once(conn):
    knowledge, letters, _ = knowing(conn)
    read(letters, KEEPER, "One.", days_ago=2)
    read(letters, KEEPER, "Two.", days_ago=2)
    things = {thing.key: thing for thing in knowledge.things(NOW)}
    assert things["person:keeper"].text == (
        "the Keeper, who writes to you: their 2 notes came 2 days ago"
    )


def test_someone_it_has_no_name_for_is_someone(conn):
    knowledge, letters, _ = knowing(conn)
    read(letters, "a stranger", "Hello?")
    things = {thing.key: thing for thing in knowledge.things(NOW)}
    assert things["person:a stranger"].text.startswith("someone, who writes to you:")


def test_a_long_letter_is_known_by_its_opening_words(conn):
    knowledge, letters, _ = knowing(conn)
    note = read(letters, KEEPER, "Hello Juniper. " + "word " * 40)
    [thing] = [t for t in knowledge.things(NOW) if t.key == letter_key(note.id)]
    assert '"Hello Juniper. word' in thing.text
    assert thing.text.endswith('..."')


def test_a_long_letter_without_spaces_is_known_by_its_opening_too(conn):
    knowledge, letters, _ = knowing(conn)
    neko = "\N{CJK UNIFIED IDEOGRAPH-732B}"  # cat, written over and over
    note = read(letters, KEEPER, neko * 1500)
    [thing] = [t for t in knowledge.things(NOW) if t.key == letter_key(note.id)]
    assert f'"{neko * LETTER_CHARS}..."' in thing.text
    assert len(thing.text) < LETTER_CHARS + 100


def test_what_it_pinned_is_known(conn):
    knowledge, _, board = knowing(conn)
    pin = board.pin(NOW - timedelta(days=1), "wish", "I wish for a lantern.")
    [thing] = [t for t in knowledge.things(NOW) if t.key == f"pin:{pin.id}"]
    assert thing.text == (
        'a wish you pinned on the noticeboard yesterday: "I wish for a lantern."'
    )
    assert thing.person is None


# --- What matters right now ------------------------------------------------------


FURUI = "\N{CJK UNIFIED IDEOGRAPH-53E4}\N{HIRAGANA LETTER I}"  # old
TOKEI = "\N{CJK UNIFIED IDEOGRAPH-6642}\N{CJK UNIFIED IDEOGRAPH-8A08}"  # clock


@pytest.mark.parametrize(
    ("name", "word"),
    [
        ("an old glass marble", "marble"),
        ("the path by the stream", "stream"),
        ("the Keeper", "keeper"),
        ("tinkering", "tinkering"),
        ("someone", None),
        ("a pocket-watch", "watch"),  # one written word, two content words
        (f"{FURUI}{TOKEI}", TOKEI),  # "old clock": the clock, every time
    ],
)
def test_a_thing_is_named_by_the_last_word_of_its_name(name, word):
    assert name_word(name) == word


def test_naming_a_thing_brings_it_up_first(conn):
    knowledge, _, _ = knowing(conn, kept=[KEY])
    lines = knowledge.known(Moment(text="Do you still have that key?"), NOW)
    assert lines[0].startswith("a rusty key, which you found")


def test_where_it_is_brings_up_the_place_and_what_was_found_there(conn):
    knowledge, _, _ = knowing(conn, kept=[KEY])
    lines = knowledge.known(Moment(place="stream"), NOW)
    assert lines[0].startswith("the path by the stream:")
    assert any(line.startswith("a rusty key") for line in lines)


def test_relevance_is_passed_on_one_step_and_no_further(conn):
    knowledge, _, _ = knowing(conn, kept=[KEY], practiced=["tinkering"])
    lines = knowledge.known(Moment(text="that key"), NOW)
    assert any(line.startswith("the path by the stream:") for line in lines)
    assert not any(line.startswith("tinkering:") for line in lines)


def test_what_is_already_in_front_of_it_passes_relevance_on_but_is_not_repeated(conn):
    knowledge, _, _ = knowing(conn, kept=[KEY])
    moment = Moment(place="stream", told=frozenset({place_key("stream")}))
    lines = knowledge.known(moment, NOW)
    assert not any(line.startswith("the path by the stream") for line in lines)
    assert any(line.startswith("a rusty key") for line in lines)


def test_sharing_distinguishing_words_brings_up_a_note(conn):
    knowledge, letters, _ = knowing(conn)
    read(letters, KEEPER, "A kingfisher flashed over the millpond today.")
    read(letters, KEEPER, "The kettle is on.", days_ago=3)
    lines = knowledge.known(Moment(text="Was that kingfisher at the millpond?"), NOW)
    assert any("kingfisher flashed" in line for line in lines)
    assert not any("kettle" in line for line in lines)
    assert not any(
        "kingfisher flashed" in line
        for line in knowledge.known(Moment(text="a kingfisher"), NOW)
    )


HERON_AND_OTTER = "the heron at the millpond, and the otter by the weir"


def test_writing_to_someone_brings_up_nothing_tied_to_anyone_else(conn):
    knowledge, letters, _ = knowing(conn)
    read(letters, KEEPER, "The heron by the millpond was huge.")
    read(letters, FRIEND, "Did you see the otter by the weir?")
    lines = knowledge.known(Moment(text=HERON_AND_OTTER, person=KEEPER), NOW)
    assert any("The heron by the millpond was huge." in line for line in lines)
    assert not any("otter" in line or "someone" in line for line in lines)


def test_writing_for_anyone_to_see_brings_up_nothing_tied_to_a_person(conn):
    knowledge, letters, board = knowing(conn)
    read(letters, KEEPER, "A lantern by moonlight would be lovely.")
    board.pin(
        NOW - timedelta(days=1), "wish", "I wish for a lantern to read by moonlight."
    )
    moment = Moment(text="a lantern by moonlight", public=True)
    lines = knowledge.known(moment, NOW)
    assert any("you pinned" in line for line in lines)
    assert not any("the Keeper" in line for line in lines)


def test_for_itself_everything_may_come_up(conn):
    knowledge, letters, _ = knowing(conn)
    read(letters, KEEPER, "The heron by the millpond was huge.")
    read(letters, FRIEND, "Did you see the otter by the weir?")
    lines = knowledge.known(Moment(text=HERON_AND_OTTER), NOW)
    assert any("The heron by the millpond was huge." in line for line in lines)
    assert any("Did you see the otter by the weir?" in line for line in lines)


def test_what_it_said_about_itself_comes_up_wherever_what_it_is_about_does(conn):
    settled = Settled(conn)
    blue = ProposedStatement(
        "favorite color", "My favorite color is blue.", "my favorite color is blue"
    )
    settled.revise(
        [blue], ["Dear Keeper, my favorite color is blue."], NOW - timedelta(days=3)
    )
    knowledge = Knowledge(TOWN, Records(settled=settled), "the Keeper")
    line = 'you have said about yourself, 3 days ago: "My favorite color is blue."'
    for moment in (
        Moment(text="What color do you like best?", person=FRIEND),
        Moment(text="a color for the noticeboard", public=True),
    ):
        assert knowledge.known(moment, NOW) == [line]
    assert knowledge.known(Moment(text="a quiet afternoon"), NOW) == []


def test_what_it_thinks_of_a_place_comes_up_with_the_place(conn):
    views = Views(conn)
    views.revise(
        [ProposedView("place:stream", "The stream wakes me up.", "loud and cold")],
        {"place:stream": ["The stream was loud and cold."]},
        {"place:stream": "the path by the stream"},
        reflection_day(NOW),
        NOW,
    )
    knowledge = Knowledge(TOWN, Records(views=views), "the Keeper")
    line = (
        "what you think of the path by the stream (you are starting to think so): "
        '"The stream wakes me up."'
    )
    assert line in knowledge.known(Moment(text="the stream", public=True), NOW)
    told = Moment(place="stream", told=frozenset({place_key("stream")}))
    assert knowledge.known(told, NOW) == [line]


def test_nothing_comes_up_when_nothing_matters(conn):
    knowledge, _, _ = knowing(conn, kept=[KEY])
    assert knowledge.known(Moment(text="a quiet afternoon"), NOW) == []


def thing(key, at=None, text=None, name=None):
    return Thing(key, text or key, frozenset(), name_word=name, at=at)


def test_among_equally_relevant_things_the_latest_comes_first():
    older = thing("a", at=NOW - timedelta(days=2), name="lamp")
    newer = thing("b", at=NOW - timedelta(days=1), name="lamp")
    timeless = thing("c", name="lamp")
    ranked = relevant([older, timeless, newer], Moment(text="the lamp"))
    assert [t.key for t in ranked] == ["b", "a", "c"]


def test_only_a_few_things_are_handed_over_within_a_fixed_size():
    many = [thing(str(n)) for n in range(MOST_THINGS + 3)]
    assert len(handed_over(many)) == MOST_THINGS
    long, short = thing("long", text="x" * MOST_CHARS), thing("short", text="y")
    assert handed_over([short, long, thing("z")]) == ["y", "z"]
