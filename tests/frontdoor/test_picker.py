"""The front door's language picker: the choice kept, and back to the page it
was on, only ever a public one."""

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


def test_the_picker_refuses_a_language_it_does_not_have(front_door):
    assert ask(front_door, "/language?to=fr&back=/")[0] == 400
