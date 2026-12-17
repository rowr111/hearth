"""A piece of its writing, whole, asked for when it is opened, so the lists stay
small however much it writes."""

import sqlite3

from hearth.making.works import WRITING, Works
from hearth.site.api.shared import Data, form_id, page, part_of, written
from hearth.site.context import PageContext
from hearth.site.translated import Translated


def writing(context: PageContext, number: str) -> Data:
    """The piece `number`, or every part of its serial, with the one it opens at
    (`shown`); no parts for a number that is none of its writing."""
    return page(
        context,
        lambda context, conn, said, _: _writing(context, conn, said, number),
    )


def _writing(
    context: PageContext, conn: sqlite3.Connection, said: Translated, number: str
) -> Data:
    works = Works(conn)
    work_id = form_id(number)
    work = works.work(work_id) if work_id is not None else None
    if work is None or work.kind != WRITING:
        return {"parts": [], "shown": 0}
    serial = works.serial(work.serial) if work.serial is not None else None
    parts = works.parts(serial.id) if serial is not None else [work]
    return {
        "parts": [
            {
                "title": written(said, part.title),
                "part": part_of(context.words, said, part, serial),
                "said": written(said, part.body),
            }
            for part in parts
        ],
        "shown": [part.id for part in parts].index(work.id),
    }
