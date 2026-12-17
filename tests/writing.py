"""What the tests of the resident's writing share (see making.works and
making.cabinet): a town morning, and a piece and a serial written then."""

from datetime import datetime

from hearth.making.works import Occasion

# A town morning, after the day began at 4 am.
NOW = datetime(2026, 11, 27, 9).astimezone()


def piece(works, title="Moss", at=NOW, body="Moss on the stones."):
    return works.piece("a poem", title, body, Occasion(at, "home"))


def serial(works, title="The Lantern Keeper", at=NOW, first="The Lamp"):
    return works.start_serial(
        title,
        "a little fiction",
        "A lamp is lit.",
        first,
        "It began.",
        Occasion(at, "home"),
    )
