"""The Who it is page: its mind, character, beliefs, views, interests and practice."""

from datetime import date, datetime, timedelta

from hearth.remembering.nights import Nights
from hearth.resident.beliefs import Beliefs
from hearth.resident.character import UNSUPPORTED_FOR, Character, Line
from hearth.resident.crafts import Craft, Crafts
from hearth.resident.interests import HOBBY_WITHIN, FormerInterest, Interest, Interests
from hearth.resident.knowhow import KnowHow
from hearth.resident.practice import Practice, Standing
from hearth.resident.settled import Settled
from hearth.resident.threads import Thread, Threads
from hearth.resident.views import FormerView, View, Views
from hearth.site.api.shared.page import Data, Page, listed, page_data, written
from hearth.site.context import PageContext
from hearth.site.paths import NOTE
from hearth.site.when import day_in_sentence_of, day_label, day_label_of
from hearth.thinking.budget import Budget
from hearth.town.clock import day_of

CHANGES_SHOWN = 30
FORMER_SHOWN = 10
FORMER_VIEWS_SHOWN = 5


def who_it_is(context: PageContext) -> Data:
    """The Who it is page, and when this was made."""
    return page_data(context, _who_it_is)


def _who_it_is(page: Page) -> Data:
    character = Character(page.conn, page.context.resident)
    beliefs = Beliefs(page.conn)
    # Who wrote the owner's lines, as the one looking is told: "you", or the owner.
    wrote = "you_wrote" if page.viewer.owner else "keeper_wrote"
    return {
        "mind": _mind(page),
        "notes": _notes_for_tomorrow(page),
        "sheet": _sheet(page, character, wrote),
        "changes": _changes(page, character, beliefs, wrote),
        "decided": _decided(page, beliefs),
        "settled": _settled(page),
        "thinks": _thinks(page),
        "into": _into(page),
        "practice": _practice(page),
        # What the day costs is the owner's alone.
        "spending": _spending(page) if page.viewer.owner else None,
    }


def _mind(page: Page) -> Data:
    """The threads on its mind, each with since when."""
    words = page.words
    return listed(
        words.say("self.on_mind", name=page.names.name),
        [
            {
                "text": _thread(page, thread),
                "since": words.say(
                    "self.threads.since",
                    day=day_in_sentence_of(words, thread.opened_at),
                ),
            }
            for thread in Threads(page.conn).open_threads()
        ],
        words.say("self.nothing_open"),
    )


def _notes_for_tomorrow(page: Page) -> Data | None:
    """The notes it left itself for tomorrow, last night, if it left any."""
    night = Nights(page.conn).latest()
    if night is None or not night.notes:
        return None
    return {
        "heading": page.words.say("self.notes_for_tomorrow", name=page.names.name),
        "items": [written(page.said, note) for note in night.notes],
    }


def _thread(page: Page, thread: Thread) -> str:
    """A thread on its mind, in its own words, with what kind it is."""
    words, said = page.words, page.said
    if thread.kind == "project" and thread.craft:
        kind = words.say("self.threads.craft_project", craft=said.text(thread.craft))
    elif thread.kind in ("project", "question"):
        kind = words.say(f"self.threads.{thread.kind}")
    elif thread.person is None:
        kind = words.say("self.threads.promise_to_self")
    else:
        someone = words.say("self.threads.someone")
        person = page.known.get(thread.person, someone)
        kind = words.say("self.threads.promise_to", person=person)
    return words.say("self.threads.item", text=said.text(thread.text), kind=kind)


def _sheet(page: Page, character: Character, wrote: str) -> Data:
    """Its character sheet: the owner's lines, then those it added itself."""
    words, said, name = page.words, page.said, page.names.name
    owner, own = character.owners_lines(), character.own_lines()
    if page.viewer.owner:
        still_wrote = words.say("self.still_you_wrote", name=name)
    else:
        keeper = page.names.keeper
        still_wrote = words.say("self.still_keeper_wrote", name=name, keeper=keeper)
    return {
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
                    "first": _first_wrote(page, line, wrote),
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
                        day=day_in_sentence_of(words, line.formed_at),
                    ),
                }
                for line in own
            ],
            still_wrote,
        ),
    }


def _first_wrote(page: Page, line: Line, wrote: str) -> str | None:
    """What the owner first wrote of a line the resident reworded, if it did."""
    if line.given is None or line.text == line.given:
        return None
    return page.words.say(
        f"self.first_{wrote}", keeper=page.names.keeper, text=page.said.text(line.given)
    )


def _changes(page: Page, character: Character, beliefs: Beliefs, wrote: str) -> Data:
    """Every change to its lines and beliefs, the owner's lines too, newest first."""
    words, said = page.words, page.said
    events: list[tuple[datetime, str, str, str]] = []
    for line in character.history():
        if line.from_owner:
            if line.dropped_at is not None:
                detail = words.say(
                    f"self.changes.{wrote}",
                    keeper=page.names.keeper,
                    evidence=said.text(line.evidence),
                )
                events.append((line.dropped_at, "let_go", line.text, detail))
            continue
        evidence = said.text(line.evidence)
        borne_out = words.say("self.changes.borne_out_by", evidence=evidence)
        events.append((line.formed_at, "added", line.text, borne_out))
        ended = line.how_it_ended
        if line.dropped_at is not None and ended == "faded":
            detail = words.say(
                "self.changes.nothing_bore_it_out", count=UNSUPPORTED_FOR.days
            )
            events.append((line.dropped_at, "faded", line.text, detail))
        elif line.dropped_at is not None and ended == "let go":
            events.append((line.dropped_at, "let_go", line.text, ""))
    for belief in beliefs.history():
        events.append((belief.formed_at, "came_to_believe", belief.text, ""))
        if belief.dropped_at is not None:
            events.append((belief.dropped_at, "stopped_believing", belief.text, ""))
    events.sort(key=lambda event: event[0], reverse=True)
    items: list[object] = [
        {
            "day": day_label_of(words, at),
            "kind": words.say(f"self.changes.{kind}"),
            "said": written(said, text),
            "detail": detail or None,
        }
        for at, kind, text, detail in events[:CHANGES_SHOWN]
    ]
    return listed(words.say("self.changed"), items, words.say("self.no_changes"))


def _decided(page: Page, beliefs: Beliefs) -> Data:
    """What it has decided, the best borne out first."""
    words = page.words
    held = sorted(beliefs.held(), key=lambda belief: belief.evidence, reverse=True)
    return listed(
        words.say("self.decided", name=page.names.name),
        [
            {
                "said": written(page.said, belief.text),
                "status": words.say("self.borne_out", count=belief.evidence),
            }
            for belief in held
        ],
        words.say("self.nothing_decided"),
    )


def _settled(page: Page) -> Data:
    """What it has said about itself, with what about and when."""
    words, said = page.words, page.said
    return listed(
        words.say("self.said", name=page.names.name),
        [
            {
                "said": written(said, statement.text),
                "status": words.say(
                    "self.said_status",
                    about=said.text(statement.about),
                    day=day_in_sentence_of(words, statement.said_at),
                ),
            }
            for statement in Settled(page.conn).held()
        ],
        words.say("self.nothing_settled"),
    )


def _thinks(page: Page) -> Data:
    """Its views now, and the latest it gave up."""
    words, views = page.words, Views(page.conn)
    return {
        **listed(
            words.say("self.thinks", name=page.names.name),
            [_view(page, view, page.today) for view in views.current()],
            words.say("self.no_views"),
        ),
        "usedTo": _used_to_think(page, views.former(FORMER_VIEWS_SHOWN)),
    }


def _view(page: Page, view: View, day: date) -> Data:
    """A view, with what it is of, how firm it is (0 to 1) and since when."""
    status = page.words.say(
        "self.view_status",
        name=page.said.text(view.name),
        firmness=f"{view.firmness_on(day):.2f}",
        day=day_in_sentence_of(page.words, view.formed_at),
    )
    return {"said": written(page.said, view.text), "status": status}


def _used_to_think(page: Page, former: list[FormerView]) -> Data | None:
    """The latest views it gave up, with why, or let lapse, if it has any."""
    if not former:
        return None
    words, said = page.words, page.said
    items = []
    for view in former:
        day = day_in_sentence_of(words, view.ended_at)
        if view.ended == "changed":
            how = words.say("self.changed_on", day=day, why=said.text(view.why or ""))
        else:
            how = words.say("self.let_go_on", day=day)
        status = words.say("self.view_ended", name=said.text(view.name), how=how)
        items.append({"said": written(said, view.text), "status": status})
    return {"heading": words.say("self.used_to_think"), "items": items}


def _into(page: Page) -> Data:
    """What it is into now, and what it used to be."""
    words, interests, day = page.words, Interests(page.conn), page.today
    return {
        **listed(
            words.say("self.into", name=page.names.name),
            [_interest(page, interests, i, day) for i in interests.active(day)],
            words.say("self.nothing_in_particular"),
        ),
        "former": _used_to_be_into(page, interests.former(FORMER_SHOWN)),
    }


def _interest(page: Page, interests: Interests, interest: Interest, day: date) -> Data:
    """An interest, with its stage, and the nights of the last few that fed it."""
    words = page.words
    stage = words.say(f"self.interests.{interest.stage}")
    if interest.last_fed is None and interest.given:
        stage = words.say("self.interests.given")
    if interest.stage == "fading" and interest.faded_on is not None:
        stage = words.say("self.interests.too_tired")
    elif interest.unfulfilling:
        stage = words.say("self.interests.not_lifting", stage=stage)
    # Mastered is kept for good, so a mastered one fading still says so.
    if interest.mastered and interest.stage == "fading":
        stage = words.say("self.interests.mastered_and", stage=stage)
    first = day - HOBBY_WITHIN + timedelta(days=1)
    fed = interests.nights_fed(interest.id, first, day)
    nights = [first + timedelta(days=n) for n in range(HOBBY_WITHIN.days)]
    return {
        "said": written(page.said, interest.name),
        "stage": stage,
        "nights": [
            {"fed": night in fed, "day": day_label(words, day_of(night))}
            for night in nights
        ],
        "label": words.say("self.fed_on", fed=len(fed), nights=HOBBY_WITHIN.days),
    }


def _used_to_be_into(page: Page, former: list[FormerInterest]) -> str | None:
    """What it used to be into, and until when, the mastered ones marked."""
    if not former:
        return None
    words = page.words
    gone = words.say("self.used_to_separator").join(
        words.say(
            "self.used_to_mastered" if interest.mastered else "self.used_to_item",
            name=page.said.text(interest.name),
            day=day_in_sentence_of(words, interest.dropped_at),
        )
        for interest in former
    )
    return words.say("self.used_to_be_into", interests=gone)


def _practice(page: Page) -> Data:
    """Each craft it has practiced or owns, with its latest note and its tips."""
    words, said, conn = page.words, page.said, page.conn
    crafts = Crafts(conn, page.context.town)
    own = {craft.name: craft for craft in crafts.own()}
    aside = {craft.name: craft for craft in crafts.set_aside()}
    standings = Practice(conn).standings()
    know_how = KnowHow(conn)
    hazy = words.say("self.practice.hazy")
    items: list[object] = []
    for craft in dict.fromkeys([*standings, *own, *aside]):
        latest = crafts.notes(craft, 1)
        items.append(
            {
                "said": written(said, craft),
                "status": _practice_status(
                    page, standings.get(craft), own.get(craft), aside.get(craft)
                ),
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
    return {
        **listed(
            words.say("self.practices", name=page.names.name),
            items,
            words.say("self.no_practice"),
        ),
        "asking": _asking(page),
    }


def _practice_status(
    page: Page, standing: Standing | None, own: Craft | None, aside: Craft | None
) -> str:
    """How many goes at a craft, its level, and since when it is own or set aside."""
    words = page.words
    if standing is None:
        status = words.say("self.practice.not_tried")
    else:
        goes = words.say("self.practice.goes", count=standing.goes)
        level = words.say(f"self.practice.levels.{standing.level}")
        if standing.rusty(page.now):
            level = words.say("self.practice.rusty", level=level)
        status = words.say("self.practice.status", goes=goes, level=level)
    if own is not None:
        since = own.answered_at or own.asked_at
        return words.say(
            "self.practice.own_since",
            status=status,
            day=day_in_sentence_of(words, since),
        )
    if aside is not None and aside.set_aside_at is not None:
        return words.say(
            "self.practice.set_aside_since",
            status=status,
            day=day_in_sentence_of(words, aside.set_aside_at),
        )
    return status


def _asking(page: Page) -> list[object] | None:
    """Its ask to learn a craft, if one is waiting, in parts: a link to answer it for
    the owner, or the owner's name for a visitor."""
    waiting = Crafts(page.conn, page.context.town).waiting()
    if waiting is None:
        return None
    words = page.words
    craft = {"said": written(page.said, waiting.name)}
    if not page.viewer.owner:
        keeper = page.names.keeper
        return words.parts("self.asking_keeper", craft=craft, keeper=keeper)
    link = {"link": {"href": NOTE, "text": words.say("self.asking_link")}}
    return words.parts("self.asking", craft=craft, link=link)


def _spending(page: Page) -> Data:
    """What the real day cost, with the allowance and translating's share if known."""
    words, allowance = page.words, page.context.allowance
    budget = Budget(page.conn, page.context.clock.real, allowance or 0.0)
    spent = f"${budget.spent_today():.2f}"
    translating = None
    if allowance is not None:
        spent = words.say("self.spent_of", spent=spent, allowance=f"${allowance:.2f}")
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
