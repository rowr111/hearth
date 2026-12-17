"""A piece of its writing, whole, asked for when it is opened, so the lists stay
small however much it writes."""

from hearth.making.works import WRITING, Works
from hearth.site.api.shared.page import Data, Page, form_id, page_data, written
from hearth.site.api.shared.works import part_of
from hearth.site.context import PageContext


def writing(context: PageContext, number: str) -> Data:
    """The piece `number`, or every part of its serial, with the one it opens at
    (`shown`); no parts for a number that is none of its writing."""
    return page_data(context, _writing, number)


def _writing(page: Page, number: str) -> Data:
    works = Works(page.conn)
    work_id = form_id(number)
    work = works.work(work_id) if work_id is not None else None
    if work is None or work.kind != WRITING:
        return {"parts": [], "shown": 0}
    serial = works.serial(work.serial) if work.serial is not None else None
    parts = works.parts(serial.id) if serial is not None else [work]
    return {
        "parts": [
            {
                "title": written(page.said, part.title),
                "part": part_of(page, part, serial),
                "said": written(page.said, part.body),
            }
            for part in parts
        ],
        "shown": [part.id for part in parts].index(work.id),
    }
