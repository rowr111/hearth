"""The front door's language picker: the choice kept, and back to the page it
was on, as it was open, only ever a public one."""

from urllib.parse import urlencode

import pytest
from front_door import NEEDS_PHP, ask

pytestmark = NEEDS_PHP


def test_the_picker_keeps_the_choice_and_goes_back_to_the_page(front_door):
    status, headers, _ = ask(front_door, "/language?to=ja&back=/details")
    assert (status, headers["Location"]) == (303, "/details")
    assert headers["Set-Cookie"] == (
        "hearth_language=ja; Max-Age=31536000; Path=/; SameSite=Lax; HttpOnly"
    )
    # Choosing what the browser asks for anyway lets the browser choose again.
    asks = {"Accept-Language": "ja"}
    headers = ask(front_door, "/language?to=ja&back=/", headers=asks)[1]
    assert headers["Set-Cookie"] == (
        "hearth_language=; Max-Age=0; Path=/; SameSite=Lax; HttpOnly"
    )


@pytest.mark.parametrize(
    "back", ["/note", "/friends", "https://elsewhere.example/", "//elsewhere", ""]
)
def test_the_picker_goes_back_only_to_a_public_page(front_door, back):
    headers = ask(front_door, f"/language?to=en&back={back}")[1]
    assert headers["Location"] == "/"


@pytest.mark.parametrize(
    ("back", "location"),
    [
        ("/details?thoughts=1&month=2026-11", "/details?thoughts=1&month=2026-11"),
        ("/?gift=1", "/?gift=1"),
        # A line break in the query stays written as one, never in the header.
        ("/?q=a%0D%0ASet-Cookie:%20x", "/?q=a%0D%0ASet-Cookie%3A%20x"),
        ("//elsewhere/?q=moss", "/"),
        ("/note?month=2026-11", "/"),
    ],
)
def test_the_picker_goes_back_with_what_the_page_had_open(front_door, back, location):
    asked = urlencode({"to": "en", "back": back})
    assert ask(front_door, f"/language?{asked}")[1]["Location"] == location


def test_the_picker_refuses_a_language_it_does_not_have(front_door):
    assert ask(front_door, "/language?to=fr&back=/")[0] == 400
