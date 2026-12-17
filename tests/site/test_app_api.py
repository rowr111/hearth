"""The app asks hearth at the addresses hearth answers: those it names (app/src/
asking/api.ts) are every page's data and every form in routes, pairing a device,
and the few served outside them, and no others."""

import re

from hearth.config import PROJECT_ROOT
from hearth.frontdoor.devices import PAIR
from hearth.site import routes

APP_API = PROJECT_ROOT / "app" / "src" / "asking" / "api.ts"
# An address of hearth's API the app names: "/api/town/cards", `/api/writing?work=`.
ADDRESS = re.compile(r"""["`](/api/[a-z/]+)""")
# What the app asks for that routes does not list, by where it is served.
SERVED_ELSEWHERE = {
    "/api/town/art": PROJECT_ROOT / "src" / "hearth" / "site" / "web.py",
    "/api/town/map": PROJECT_ROOT / "src" / "hearth" / "site" / "web.py",
    "/api/answer": PROJECT_ROOT / "frontdoor" / "src" / "owner.php",
}


def test_the_app_asks_hearth_at_every_address_it_answers_and_no_other():
    named = set(ADDRESS.findall(APP_API.read_text(encoding="utf-8")))
    answered = {*routes.APP_DATA, *routes.APP_ACTIONS, *routes.DOOR_ACTIONS, PAIR}
    assert named == answered | SERVED_ELSEWHERE.keys()
    for address, served_by in SERVED_ELSEWHERE.items():
        assert address in served_by.read_text(encoding="utf-8")
