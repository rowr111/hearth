"""What every page has around it: the language it is in, its title, the resident's
name and what it is, the menu for this view, the language picker, and the
speaker's words for the pages that show it; and the
version of what hearth serves, so an open page loads itself again when it
changes. And who is logged in, for the top right corner (see me)."""

from hearth.languages import LANGUAGES
from hearth.site.api.shared import Data
from hearth.site.context import PageContext
from hearth.site.paths import (
    ABOUT,
    DAYS,
    DETAILS,
    FRIENDS,
    GIFT_OPEN,
    LETTERS,
    MEMORIES,
    TOWN,
    WHO_IT_IS,
    note_page,
)
from hearth.site.words import Words


def frame(context: PageContext) -> Data:
    """What every page has around it: the language it is in, its title, the
    resident's name and what it is, the menu for this view (see menu_links) and
    the button it folds behind on a phone-sized screen, the language picker's label
    and choices, and the speaker's words, for the pages that show it (its name; on,
    off, or waiting to be heard; and its volume's name). `version` is that of what
    hearth serves (see page_version, and PageServer for the app's part): a page
    given another one than it was first given loads itself again, as after a
    restart with new files or a new build of the app."""
    words, names = context.words, context.names
    return {
        "version": context.assets.version,
        "lang": context.language,
        "title": words.say("layout.title", name=names.name),
        "name": names.name,
        "subtitle": subtitle(context),
        "menu": menu_links(words, names.name, context.visitor),
        "menuLabel": words.say("menu.button"),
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


def subtitle(context: PageContext) -> str:
    """What the resident is, and where it lives, under its name in the header."""
    words, names = context.words, context.names
    if names.town:
        return words.say("layout.subtitle_town", species=names.species, town=names.town)
    return words.say("layout.subtitle", species=names.species)


def menu_links(words: Words, name: str, visitor: bool = False) -> list[Data]:
    """The menu's pages, each by its path and its label: the owner's; or a
    `visitor`'s, who reads the letters on the Letters page, and has neither the note
    page nor the Friends page. The About page is last, in both. Where to leave a
    note (see note_page), and the Town page with the form to leave a gift open, are
    in the menu only while it is folded behind its button on a phone-sized screen
    (`phone`), as on a wider one the Town page's column has them; the gift's only
    for someone logged in (`loggedIn`: the owner, or a friend at the front door),
    as no one else may leave one."""
    links: list[Data] = [
        {"path": TOWN, "label": words.say("menu.town")},
        {"path": WHO_IT_IS, "label": words.say("menu.self", name=name)},
        {"path": DAYS, "label": words.say("menu.days", name=name)},
        {"path": MEMORIES, "label": words.say("menu.memories")},
        {"path": DETAILS, "label": words.say("menu.details")},
    ]
    if visitor:
        links.append({"path": LETTERS, "label": words.say("menu.letters")})
    links += [
        {"path": note_page(visitor), "label": words.say("menu.note"), "phone": True},
        {
            "path": GIFT_OPEN,
            "label": words.say("menu.gift"),
            "phone": True,
            "loggedIn": True,
        },
    ]
    if not visitor:
        links.append({"path": FRIENDS, "label": words.say("menu.friends")})
    links.append({"path": ABOUT, "label": words.say("menu.about")})
    return links
