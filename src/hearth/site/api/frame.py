"""What every page has around it, and who is logged in, for the top right corner."""

from hearth.languages import LANGUAGES
from hearth.site.api.shared.page import Data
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
    """What every page has around it: its language, title, the resident's name, the
    menu, the language picker, the speaker's words, and the words of the page shown
    if a page fails to draw, with whether the viewer is the owner (who is shown
    why). `version` is that of what hearth serves (see page_version): a page given
    another than it first had loads itself again, as after a restart with new files
    or a new build of the app."""
    words, names = context.words, context.names
    return {
        "version": context.assets.version,
        "lang": context.language,
        "title": words.say("layout.title", name=names.name),
        "name": names.name,
        "subtitle": subtitle(context),
        "owner": context.viewer.owner,
        "menu": menu_links(words, names.name, context.viewer.owner),
        "menuLabel": words.say("menu.button"),
        "error": {
            "title": words.say("errors.title"),
            "failed": words.say("errors.page_failed"),
            "retry": words.say("errors.retry"),
            "home": words.say("errors.home"),
        },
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
    """Who is logged in, for every page's top right corner: the owner, on their own
    page here, with nothing to log out of; no one in the public view. (At the front
    door, the door says who.)"""
    return {"name": context.names.keeper if context.viewer.owner else None}


def subtitle(context: PageContext) -> str:
    """What the resident is, and where it lives, under its name in the header."""
    words, names = context.words, context.names
    if names.town:
        return words.say("layout.subtitle_town", species=names.species, town=names.town)
    return words.say("layout.subtitle", species=names.species)


def menu_links(words: Words, name: str, owner: bool = True) -> list[Data]:
    """The menu's pages, by path and label: the `owner`'s, or anyone else's, who
    reads the letters on the Letters page and has no note or Friends page. Where to
    leave a note and the Town page with the gift form open show only on a
    phone-sized screen (`phone`), as the Town page's column has them on a wider
    one; the gift's only for someone logged in (`loggedIn`), as no one else may
    leave one."""
    links: list[Data] = [
        {"path": TOWN, "label": words.say("menu.town")},
        {"path": WHO_IT_IS, "label": words.say("menu.self", name=name)},
        {"path": DAYS, "label": words.say("menu.days", name=name)},
        {"path": MEMORIES, "label": words.say("menu.memories")},
        {"path": DETAILS, "label": words.say("menu.details")},
    ]
    if not owner:
        links.append({"path": LETTERS, "label": words.say("menu.letters")})
    links += [
        {"path": note_page(owner), "label": words.say("menu.note"), "phone": True},
        {
            "path": GIFT_OPEN,
            "label": words.say("menu.gift"),
            "phone": True,
            "loggedIn": True,
        },
    ]
    if owner:
        links.append({"path": FRIENDS, "label": words.say("menu.friends")})
    links.append({"path": ABOUT, "label": words.say("menu.about")})
    return links
