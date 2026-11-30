"""The Who it is page: what is on its mind; its character sheet, the owner's lines
beside its own; how its lines and beliefs have changed; what it has decided; what it
has said about itself; what it thinks, and used to think; what it is into; its
practice, with its latest note on each craft and any ask to learn a new one; and
what today has cost (the owner's alone)."""

import sqlite3
from collections.abc import Mapping
from datetime import date, datetime, timedelta

from hearth.mail.people import People
from hearth.remembering.nights import Nights
from hearth.resident.character import UNSUPPORTED_FOR, Character, how_it_ended
from hearth.resident.crafts import Crafts
from hearth.resident.growth import Growth
from hearth.resident.interests import HOBBY_WITHIN, FormerInterest, Interest, Interests
from hearth.resident.knowhow import KnowHow
from hearth.resident.practice import Practice
from hearth.resident.settled import Settled
from hearth.resident.threads import Thread, Threads
from hearth.resident.views import FormerView, View, Views
from hearth.site.api.shared import Data, label_day, listed, page, written
from hearth.site.pages import PageContext
from hearth.site.translated import Translated
from hearth.site.when import day_in_sentence, day_label
from hearth.site.words import Words
from hearth.thinking.budget import Budget
from hearth.town.clock import day_number, day_of, real_clock, reflection_day

CHANGES_SHOWN = 30
FORMER_SHOWN = 10
FORMER_VIEWS_SHOWN = 5


def who_it_is(context: PageContext) -> Data:
    """The Who it is page (see the top), and when this was made."""
    return page(context, _who_it_is)


def _who_it_is(
    context: PageContext, conn: sqlite3.Connection, said: Translated, now: datetime
) -> Data:
    words, names = context.words, context.names
    name, keeper = names.name, names.keeper
    day = reflection_day(now)
    character = Character(conn, context.resident)
    owner, own = context.resident.lines, character.own_lines()
    open_threads = Threads(conn).open_threads()
    interests = Interests(conn)
    active = interests.active(day)
    growth = Growth(conn)
    views = Views(conn)
    people = People(conn).known(keeper)
    beliefs = sorted(growth.beliefs(), key=lambda b: b.evidence, reverse=True)
    if context.visitor:
        wrote = _tile(words, "written_by", len(owner), name, keeper=keeper)
        still_wrote = words.say("self.still_keeper_wrote", name=name, keeper=keeper)
    else:
        wrote = _tile(words, "written", len(owner), name)
        still_wrote = words.say("self.still_you_wrote", name=name)
    return {
        "tiles": [
            wrote,
            _tile(words, "added", len(own), name),
            _tile(words, "on_mind", len(open_threads), name),
            _tile(words, "into", len(active), name),
        ],
        "mind": {
            **listed(
                words.say("self.on_mind", name=name),
                [
                    {
                        "text": _thread(words, said, thread, people),
                        "since": words.say(
                            "self.threads.since", day=_day(words, thread.opened_at)
                        ),
                    }
                    for thread in open_threads
                ],
                words.say("self.nothing_open"),
            ),
            "notes": _notes_for_tomorrow(words, conn, said),
        },
        "sheet": {
            "heading": words.say("self.sheet"),
            "count": words.say(
                "self.sheet_count", written=len(owner), added=len(own), name=name
            ),
            "written": listed(
                words.say("self.written_for", name=name),
                [
                    {
                        "said": written(said, line.text),
                        "locked": words.say("self.locked") if line.locked else None,
                    }
                    for line in owner
                ],
                words.say("self.none_written"),
            ),
            "own": listed(
                words.say("self.added_by", name=name),
                [
                    {
                        "said": written(said, line.text),
                        "evidence": words.say(
                            "self.borne_out_on",
                            count=line.nights,
                            evidence=said.text(line.evidence),
                            day=_day(words, line.formed_at),
                        ),
                    }
                    for line in own
                ],
                still_wrote,
            ),
        },
        "changes": listed(
            words.say("self.changed"),
            _changes(words, said, character, growth),
            words.say("self.no_changes"),
        ),
        "decided": listed(
            words.say("self.decided", name=name),
            [
                {
                    "said": written(said, belief.text),
                    "status": words.say("self.borne_out", count=belief.evidence),
                }
                for belief in beliefs
            ],
            words.say("self.nothing_decided"),
        ),
        "settled": listed(
            words.say("self.said", name=name),
            [
                {
                    "said": written(said, statement.text),
                    "status": words.say(
                        "self.said_status",
                        about=said.text(statement.about),
                        day=_day(words, statement.said_at),
                    ),
                }
                for statement in Settled(conn).held()
            ],
            words.say("self.nothing_settled"),
        ),
        "thinks": {
            **listed(
                words.say("self.thinks", name=name),
                [_view(words, said, view, day) for view in views.current()],
                words.say("self.no_views"),
            ),
            "usedTo": _used_to_think(words, said, views.former(FORMER_VIEWS_SHOWN)),
        },
        "into": {
            **listed(
                words.say("self.into", name=name),
                [_interest(words, said, interests, i, day) for i in active],
                words.say("self.nothing_in_particular"),
            ),
            "former": _used_to_be_into(words, said, interests.former(FORMER_SHOWN)),
        },
        "practice": {
            **listed(
                words.say("self.practices", name=name),
                _practice(conn, context, said, now),
                words.say("self.no_practice"),
            ),
            "asking": _asking(conn, context, said),
        },
        # What the day costs is the owner's alone.
        "spending": None if context.visitor else _spending(context, conn),
    }


def _day(words: Words, at: datetime) -> str:
    """The town's day a moment fell on, within a sentence: "since day 3 of year
    1"."""
    return day_in_sentence(words, day_number(at))


def _tile(words: Words, key: str, number: int, name: str, **more: object) -> Data:
    """A count at the top of the page, and what it counts."""
    said = words.say(f"self.tiles.{key}", count=number, name=name, **more)
    return {"number": number, "label": said}


def _notes_for_tomorrow(
    words: Words, conn: sqlite3.Connection, said: Translated
) -> Data | None:
    """The notes it left itself for tomorrow, last night, if it left any."""
    night = Nights(conn).latest()
    if night is None or not night.notes:
        return None
    return {
        "heading": words.say("self.notes_for_tomorrow"),
        "items": [written(said, note) for note in night.notes],
    }


def _thread(
    words: Words, said: Translated, thread: Thread, people: Mapping[str, str]
) -> str:
    """A thread on its mind, in the page's words: its own words, and what kind of
    thread it is ("a promise to the Keeper"). `people` names the people it knows
    by their internal keys. (The mind has its own, see threads.describe.)"""
    if thread.kind == "project" and thread.craft:
        kind = words.say("self.threads.craft_project", craft=said.text(thread.craft))
    elif thread.kind in ("project", "question"):
        kind = words.say(f"self.threads.{thread.kind}")
    elif thread.person is None:
        kind = words.say("self.threads.promise_to_self")
    else:
        someone = words.say("self.threads.someone")
        person = people.get(thread.person, someone)
        kind = words.say("self.threads.promise_to", person=person)
    return words.say("self.threads.item", text=said.text(thread.text), kind=kind)


def _changes(
    words: Words, said: Translated, character: Character, growth: Growth
) -> list[object]:
    """Every change to its own lines and its beliefs, newest first."""
    events: list[tuple[datetime, str, str, str]] = []
    for line in character.history():
        evidence = said.text(line.evidence)
        borne_out = words.say("self.changes.borne_out_by", evidence=evidence)
        events.append((line.formed_at, "added", line.text, borne_out))
        ended = how_it_ended(line)
        if line.dropped_at is not None and ended == "faded":
            detail = words.say(
                "self.changes.nothing_bore_it_out", count=UNSUPPORTED_FOR.days
            )
            events.append((line.dropped_at, "faded", line.text, detail))
        elif line.dropped_at is not None and ended == "let go":
            events.append((line.dropped_at, "let_go", line.text, ""))
    for belief in growth.belief_history():
        events.append((belief.formed_at, "came_to_believe", belief.text, ""))
        if belief.dropped_at is not None:
            events.append((belief.dropped_at, "stopped_believing", belief.text, ""))
    events.sort(key=lambda event: event[0], reverse=True)
    return [
        {
            "day": label_day(words, at),
            "kind": words.say(f"self.changes.{kind}"),
            "said": written(said, text),
            "detail": detail or None,
        }
        for at, kind, text, detail in events[:CHANGES_SHOWN]
    ]


def _view(words: Words, said: Translated, view: View, day: date) -> Data:
    """A view, with what it is of, how firm it is (0 to 1) and since when."""
    status = words.say(
        "self.view_status",
        name=said.text(view.name),
        firmness=f"{view.firmness_on(day):.2f}",
        day=_day(words, view.formed_at),
    )
    return {"said": written(said, view.text), "status": status}


def _used_to_think(
    words: Words, said: Translated, former: list[FormerView]
) -> Data | None:
    """The latest views it gave up, with why, or let lapse, if it has any."""
    if not former:
        return None
    items = []
    for view in former:
        day = _day(words, view.ended_at)
        if view.ended == "changed":
            how = words.say("self.changed_on", day=day, why=said.text(view.why or ""))
        else:
            how = words.say("self.let_go_on", day=day)
        status = words.say("self.view_ended", name=said.text(view.name), how=how)
        items.append({"said": written(said, view.text), "status": status})
    return {"heading": words.say("self.used_to_think"), "items": items}


def _interest(
    words: Words,
    said: Translated,
    interests: Interests,
    interest: Interest,
    day: date,
) -> Data:
    """An interest, with its stage, and the nights of the last few that fed it."""
    named = interest.stage if interest.stage in ("spark", "hobby", "fading") else None
    stage = words.say(f"self.interests.{named or 'curious'}")
    if interest.last_fed is None and interest.given:
        stage = words.say("self.interests.given")
    if interest.stage == "fading" and interest.faded_on is not None:
        stage = words.say("self.interests.too_tired")
    elif interest.unfulfilling:
        stage = words.say("self.interests.not_lifting", stage=stage)
    first = day - HOBBY_WITHIN + timedelta(days=1)
    fed = interests.nights_fed(interest.id, first, day)
    nights = [first + timedelta(days=n) for n in range(HOBBY_WITHIN.days)]
    return {
        "said": written(said, interest.name),
        "stage": stage,
        "nights": [
            {"fed": night in fed, "day": day_label(words, day_of(night))}
            for night in nights
        ],
        "label": words.say("self.fed_on", fed=len(fed), nights=HOBBY_WITHIN.days),
    }


def _used_to_be_into(
    words: Words, said: Translated, former: list[FormerInterest]
) -> str | None:
    """What it used to be into, and until when, if anything."""
    if not former:
        return None
    gone = words.say("self.used_to_separator").join(
        words.say(
            "self.used_to_item",
            name=said.text(interest.name),
            day=_day(words, interest.dropped_at),
        )
        for interest in former
    )
    return words.say("self.used_to_be_into", interests=gone)


def _practice(
    conn: sqlite3.Connection, context: PageContext, said: Translated, now: datetime
) -> list[object]:
    """Each craft it has practiced, and each of its own not yet tried: how many goes,
    its level and whether it is rusty, since when it is its own or set aside, its
    latest note on it, and what it has worked out about it, hazy tips marked."""
    words = context.words
    crafts = Crafts(conn, context.town)
    own = {craft.name: craft for craft in crafts.own()}
    aside = {craft.name: craft for craft in crafts.set_aside()}
    standings = Practice(conn).standings()
    know_how = KnowHow(conn)
    hazy = words.say("self.practice.hazy")
    items: list[object] = []
    for craft in dict.fromkeys([*standings, *own, *aside]):
        standing = standings.get(craft)
        if standing is None:
            status = words.say("self.practice.not_tried")
        else:
            goes = words.say("self.practice.goes", count=standing.goes)
            level = words.say(f"self.practice.levels.{standing.level}")
            if standing.rusty(now):
                level = words.say("self.practice.rusty", level=level)
            status = words.say("self.practice.status", goes=goes, level=level)
        if craft in own:
            since = own[craft].answered_at or own[craft].asked_at
            status = words.say(
                "self.practice.own_since", status=status, day=_day(words, since)
            )
        elif craft in aside and aside[craft].set_aside_at is not None:
            status = words.say(
                "self.practice.set_aside_since",
                status=status,
                day=_day(words, aside[craft].set_aside_at),
            )
        latest = crafts.notes(craft, 1)
        items.append(
            {
                "said": written(said, craft),
                "status": status,
                "note": written(said, latest[0].text) if latest else None,
                "tips": [
                    {
                        "said": written(said, tip.text),
                        "hazy": hazy if tip.hazy else None,
                    }
                    for tip in know_how.tips(craft)
                ],
            }
        )
    return items


def _asking(
    conn: sqlite3.Connection, context: PageContext, said: Translated
) -> list[object] | None:
    """Its ask to learn a craft, if one is waiting for an answer, in parts: with a
    link to answer it, for the owner; asking the owner, by name, for a visitor."""
    waiting = Crafts(conn, context.town).waiting()
    if waiting is None:
        return None
    words = context.words
    craft = {"said": written(said, waiting.name)}
    if context.visitor:
        keeper = context.names.keeper
        return words.parts("self.asking_keeper", craft=craft, keeper=keeper)
    link = {"link": {"href": "/note", "text": words.say("self.asking_link")}}
    return words.parts("self.asking", craft=craft, link=link)


def _spending(context: PageContext, conn: sqlite3.Connection) -> Data:
    """What the real day has cost so far, and translating's share of it, of the
    most it may, when the allowance is known (see budget)."""
    words = context.words
    budget = Budget(conn, real_clock(context.clock), context.allowance or 0.0)
    spent = f"${budget.spent_today():.2f}"
    translating = None
    if context.allowance is not None:
        spent = words.say(
            "self.spent_of", spent=spent, allowance=f"${context.allowance:.2f}"
        )
        translating = words.say(
            "self.translating",
            spent=f"${budget.translating_today():.2f}",
            ceiling=f"${budget.translating_ceiling():.2f}",
        )
    return {
        "heading": words.say("self.spending"),
        "spent": words.say("self.spent", count=budget.calls_today(), spent=spent),
        "translating": translating,
    }
