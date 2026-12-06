"""The About page: what anyone watching may want to know, as questions, each with
its answer: who the resident is, and that no one controls it; how it changes, with
a link to the page on who it is now, and its needs; how to interact with it, and
what friends can do, with how many notes and gifts each may leave in any 24 hours
of real time, and a link to the front door's page on how logging in works; how the
site is kept safe for all ages, and what the resident can do: look things up on the
web, said only where it can, and nothing more than it makes; the town's daytime and
weather: how long its day takes here, and where its weather is from; and what is
kept about whoever watches, which ends by pointing friends to how logging in works.
The app shows that sentence at the front door alone, the only place that page is,
and elsewhere the link to it as its words alone."""

from hearth.site.api.shared import Data, updated
from hearth.site.context import PageContext
from hearth.town.clock import TownClock

# The questions, in the order they show, each by its table in the wording
# ([about.<question>]), with the entries that are its answer's paragraphs.
QUESTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("who", ("answer",)),
    ("grows", ("answer", "needs")),
    ("interact", ("answer", "friends", "friendship")),
    ("safety", ("answer", "search", "limits")),
    ("time", ("answer",)),
    ("kept", ("answer",)),
)
# The paragraph saying it looks things up on the web, said only where it can; the
# question on the town's time, which says where its weather is from too; and the
# one that points friends to how logging in works.
SEARCH = "search"
TIME = "time"
KEPT = "kept"
# Where the front door tells how logging in works, and where the app shows who the
# resident is now.
HOW_LOGGING_IN_WORKS = "/logging-in"
WHO_IT_IS = "/self"
# A day, in minutes of real time.
DAY_MINUTES = 24 * 60


def about(context: PageContext) -> Data:
    """The About page: each question with its answer's paragraphs, each in parts
    (see _places); for the one on what is kept, the sentence pointing friends to
    how logging in works, with its link (see how). And when this was made."""
    words = context.words
    places = _places(context)
    return {
        "updated": updated(context),
        "questions": [
            {
                "question": words.say(f"about.{key}.question", **_names(context)),
                "answer": [
                    words.parts(f"about.{key}.{paragraph}", **places)
                    for paragraph in _paragraphs(context, key, paragraphs)
                ],
                "how": how(context) if key == KEPT else None,
            }
            for key, paragraphs in QUESTIONS
        ],
    }


def how(context: PageContext) -> list[object]:
    """The sentence pointing friends to the front door's page on how logging in
    works, in parts, with the link to it, worded as that page's title."""
    return context.words.parts(
        "about.kept.how", how=_how_link(context), **_names(context)
    )


def _places(context: PageContext) -> dict[str, object]:
    """What the answers' named places are filled with: the resident's names (see
    _names); the links to the page on who it is now, worded as the menu has it,
    and to how logging in works; how many notes and gifts a friend may leave in a
    day; how long a day in the town takes here (see _day); and where its weather is
    from, if the owner has said."""
    words, names, friends = context.words, context.names, context.friends
    who_it_is = {"href": WHO_IT_IS, "text": words.say("menu.self", name=names.name)}
    return {
        **_names(context),
        "self": {"link": who_it_is},
        "how": _how_link(context),
        "notes": words.say("about.interact.notes", count=friends.notes),
        "gifts": words.say("about.interact.gifts", count=friends.gifts),
        "day": _day(context),
        "place": context.weather_place,
    }


def _how_link(context: PageContext) -> dict[str, object]:
    """The link to the front door's page on how logging in works, worded as that
    page's title."""
    text = context.words.say("door.how_title")
    return {"link": {"href": HOW_LOGGING_IN_WORKS, "text": text}}


def _paragraphs(
    context: PageContext, key: str, paragraphs: tuple[str, ...]
) -> tuple[str, ...]:
    """The entries that are a question's answer's paragraphs: without the one on
    looking things up on the web where it cannot; for the town's time, with the one
    on its weather after (see _weather)."""
    if not context.searching:
        paragraphs = tuple(entry for entry in paragraphs if entry != SEARCH)
    if key == TIME:
        return (*paragraphs, *_weather(context))
    return paragraphs


def _weather(context: PageContext) -> tuple[str, ...]:
    """The time question's paragraph on the weather: where it is from, if the owner
    has named the place; that it is real, if not; or none, without weather."""
    if not context.weather:
        return ()
    return ("weather",) if context.weather_place else ("real_weather",)


def _day(context: PageContext) -> str:
    """How long a day in the town takes here, in real time, at its pace now (a clock
    that is not the town's runs at real time): in whole hours, with the minutes if
    it does not come to whole hours, or in minutes alone under an hour; to the
    nearest minute, and never none."""
    clock, words = context.clock, context.words
    pace = clock.paces[-1].pace if isinstance(clock, TownClock) else 1.0
    hours, minutes = divmod(max(1, round(DAY_MINUTES / pace)), 60)
    if not minutes:
        return words.say("about.time.hours", count=hours)
    if not hours:
        return words.say("about.time.minutes", count=minutes)
    return words.say(
        "about.time.hours_and_minutes",
        hours=words.say("about.time.hours", count=hours),
        minutes=words.say("about.time.minutes", count=minutes),
    )


def _names(context: PageContext) -> dict[str, str]:
    """What the answers' named places are filled with: the resident's name and
    species, and what it calls the owner."""
    names = context.names
    return {"name": names.name, "species": names.species, "keeper": names.keeper}
