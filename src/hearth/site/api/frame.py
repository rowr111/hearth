"""What every page has around it: the language it is in, its title, the resident's
name and what it is, the menu for this view, and the language picker; and the
version of what hearth serves, so an open page loads itself again when it
changes."""

import html

from hearth.site.api.shared import Data
from hearth.site.language import LANGUAGES
from hearth.site.pages import PageContext, held_count, menu_links, subtitle


def frame(context: PageContext) -> Data:
    """What every page has around it: the language it is in, its title, the
    resident's name and what it is, the menu for this view (see menu_links), and
    the language picker's label and choices. `version` is that of what hearth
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
            # Their labels and names are HTML, for the pages; here, as text.
            "choices": [
                {
                    "code": language.code,
                    "label": html.unescape(language.label),
                    "name": html.unescape(language.name),
                }
                for language in LANGUAGES.values()
            ],
        },
    }
