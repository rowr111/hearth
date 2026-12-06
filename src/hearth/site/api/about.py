"""The About page: what anyone watching may want to know, as questions, each with
its answer: who the resident is, whether anyone controls it, how it changes, what
each page in the menu shows, what can be clicked in the town, why the town's time
is its own, how friends write and leave gifts, and what is kept about whoever
watches, which ends by pointing friends to the front door's page on how logging
in works (the app shows that at the front door alone, the only place it is)."""

from hearth.site.api.frame import menu_links
from hearth.site.api.shared import Data, updated
from hearth.site.context import PageContext

# The questions, in the order they show, each by its table in the wording
# ([about.<question>]), with the entries that are its answer's paragraphs.
QUESTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("who", ("answer",)),
    ("control", ("answer",)),
    ("grows", ("answer",)),
    ("pages", ("answer",)),
    ("clicking", ("answer", "sound")),
    ("time", ("answer",)),
    ("writing", ("answer",)),
    ("kept", ("answer",)),
)
# The question that lists the menu's pages, and the one that points friends to how
# logging in works.
PAGES = "pages"
KEPT = "kept"
# What each page in the menu shows, by its path: its entry in [about.pages.shows].
SHOWS = {
    "/": "town",
    "/self": "self",
    "/days": "days",
    "/memories": "memories",
    "/details": "details",
    "/letters": "letters",
    "/note": "note",
    "/friends": "friends",
}
# Where the front door tells how logging in works.
HOW_LOGGING_IN_WORKS = "/logging-in"


def about(context: PageContext) -> Data:
    """The About page: each question with its answer's paragraphs; for the one on
    the pages, each page in this view's menu with what it shows; for the one on
    what is kept, the sentence pointing friends to how logging in works, with its
    link (see how). And when this was made."""
    words = context.words
    values = _names(context)
    return {
        "updated": updated(context),
        "questions": [
            {
                "question": words.say(f"about.{key}.question", **values),
                "answer": [
                    words.say(f"about.{key}.{paragraph}", **values)
                    for paragraph in paragraphs
                ],
                "pages": _pages(context) if key == PAGES else None,
                "how": how(context) if key == KEPT else None,
            }
            for key, paragraphs in QUESTIONS
        ],
    }


def how(context: PageContext) -> list[object]:
    """The sentence pointing friends to the front door's page on how logging in
    works, in parts, with the link to it, worded as that page's title."""
    words = context.words
    link = {"href": HOW_LOGGING_IN_WORKS, "text": words.say("door.how_title")}
    return words.parts("about.kept.how", how={"link": link}, **_names(context))


def _pages(context: PageContext) -> list[list[object]]:
    """Each page in this view's menu (the owner's, or anyone watching's): what it
    shows, in parts, with its link in it, worded as the menu has it."""
    words, names = context.words, context.names
    return [
        words.parts(
            f"about.pages.shows.{SHOWS[path]}",
            page={"link": {"href": path, "text": label}},
            **_names(context),
        )
        for path, label in menu_links(words, names.name, visitor=context.visitor)
        if path in SHOWS
    ]


def _names(context: PageContext) -> dict[str, str]:
    """What the answers' named places are filled with: the resident's name and
    species, and what it calls the owner."""
    names = context.names
    return {"name": names.name, "species": names.species, "keeper": names.keeper}
