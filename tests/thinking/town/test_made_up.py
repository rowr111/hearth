"""The checks every find and gift the model makes up goes through."""

from hearth.thinking.town.made_up import Thing, made_up_thing


def test_the_checks_are_shared_and_logged_as_what_was_made_up(caplog):
    good = {"name": "a fig roll", "rest": " in a paper twist. "}
    assert made_up_thing(good, False, (), "raccoon", "gift made up") == Thing(
        "a fig roll", "a fig roll in a paper twist"
    )
    nameless = {"name": "fig roll", "rest": ""}
    assert made_up_thing(nameless, False, (), "raccoon", "gift made up") is None
    assert "gift made up" in caplog.text
