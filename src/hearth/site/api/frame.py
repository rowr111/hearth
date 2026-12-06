"""What every page has around it: the language it is in, its title, the resident's
name and what it is, the menu for this view, the language picker, and the
speaker's words for the pages that show it; and the
version of what hearth serves, so an open page loads itself again when it
changes. And who is logged in, for the top right corner (see me)."""

from hearth.languages import LANGUAGES
from hearth.mail.letters import Letters
from hearth.site.api.shared import Data
from hearth.site.context import PageContext, read_only
from hearth.site.words import Words


def frame(context: PageContext) -> Data:
    """What every page has around it: the language it is in, its title, the
    resident's name and what it is, the menu for this view (see menu_links), the
    language picker's label and choices, and the speaker's words, for the pages
    that show it (its name; on, off, or waiting to be heard; and its volume's
    name). `version` is that of what hearth
    serves (see page_version, and PageServer for the app's part): a page given
    another one than it was first given loads itself again, as after a restart
    with new files or a new build of the app."""
    words, names = context.words, context.names
    held = held_count(context)
    return {
        "version": context.version,
        "lang": context.language,
        "title": words.say("layout.title", name=names.name),
        "name": names.name,
        "subtitle": subtitle(context),
        "menu": [
            {"path": path, "label": label}
            for path, label in menu_links(words, names.name, held, context.visitor)
        ],
        "languages": {
            "label": words.say("picker.label"),
            "choices": [
                {"code": language.code, "label": language.label, "name": language.name}
                for language in LANGUAGES.values()
            ],
        },
        "speaker": {
            key: words.say(f"speaker.{key}")
            for key in ("label", "on", "off", "waiting", "volume")
        },
    }


def me(context: PageContext) -> Data:
    """Who is logged in, for the top right corner of every page: on the owner's own
    page here, the owner, by the name the pages give them, with nothing to log out
    of; in the public view, no one. (At the front door, the door says who is, with
    the words to log out; see its signing_in.php.)"""
    return {"name": None if context.visitor else context.names.keeper}


def held_count(context: PageContext) -> int:
    """How many friends' notes are held for the owner, for the menu to say: none,
    in the public view."""
    if context.visitor:
        return 0
    with read_only(context.database) as conn:
        return len(Letters(conn).held())


def subtitle(context: PageContext) -> str:
    """What the resident is, and where it lives, under its name in the header."""
    words, names = context.words, context.names
    if names.town:
        return words.say("layout.subtitle_town", species=names.species, town=names.town)
    return words.say("layout.subtitle", species=names.species)


def menu_links(
    words: Words, name: str, held: int = 0, visitor: bool = False
) -> list[tuple[str, str]]:
    """The menu's pages, each by its path and its label: the owner's, whose Friends
    page says how many notes are `held` for them, if any; or a `visitor`'s, who
    reads the letters on the Letters page, and has neither the note page nor the
    Friends page. The About page is last, in both."""
    links = [
        ("/", words.say("menu.town")),
        ("/self", words.say("menu.self", name=name)),
        ("/days", words.say("menu.days", name=name)),
        ("/memories", words.say("menu.memories")),
        ("/details", words.say("menu.details")),
    ]
    if visitor:
        links.append(("/letters", words.say("menu.letters")))
    else:
        friends = (
            words.say("menu.friends_held", count=held)
            if held
            else words.say("menu.friends")
        )
        links += [("/note", words.say("menu.note")), ("/friends", friends)]
    links.append(("/about", words.say("menu.about")))
    return links
