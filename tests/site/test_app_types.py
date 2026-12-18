"""The app's types of what hearth sends name the same things as hearth: the Town
page's cards (TownCards in app/src/data/town.ts) are hearth's (see townmap.CARDS)."""

import re

from hearth.config import PROJECT_ROOT
from hearth.site.townmap import CARDS

APP_TOWN = PROJECT_ROOT / "app" / "src" / "data" / "town.ts"
# The app's type of the Town page's cards, to the end of its block.
TOWN_CARDS = re.compile(
    r"^export type TownCards = \{$(.*?)^\};$", re.MULTILINE | re.DOTALL
)
# A card in it: one of its own fields, as `  mail: {`.
CARD = re.compile(r"^  (\w+):", re.MULTILINE)


def test_the_app_s_town_cards_are_hearth_s():
    [cards] = TOWN_CARDS.findall(APP_TOWN.read_text(encoding="utf-8"))
    assert sorted(CARD.findall(cards)) == sorted(CARDS)
