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
    """What every page has around it. A page whose `version` changes from the one it
    first had loads itself again, as after a new build."""
    words, names = context.words, context.names
    return {
        "version": context.assets.version,
        "lang": context.language,
        "title": words.say("layout.title", name=names.name),
        "skip": words.say("layout.skip"),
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
    """Who is logged in, for the top right corner: the owner here, no one in the public
    view; at the front door, the door says who."""
    return {"name": context.names.keeper if context.viewer.owner else None}


def subtitle(context: PageContext) -> str:
    """What the resident is, and where it lives, under its name in the header."""
    words, names = context.words, context.names
    if names.town:
        return words.say("layout.subtitle_town", species=names.species, town=names.town)
    return words.say("layout.subtitle", species=names.species)


def menu_links(words: Words, name: str, owner: bool = True) -> list[Data]:
    """The menu's pages, by path and label, for the owner or anyone else. `phone` ones
    show only on a phone-sized screen, as the Town page has them on a wider one;
    `loggedIn` ones only for someone logged in."""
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
