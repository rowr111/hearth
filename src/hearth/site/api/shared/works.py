"""What it made, as the pages list it: its writing, paintings and tunes."""

import functools
from collections.abc import Callable, Sequence
from datetime import datetime

from hearth.making.paintings import PICTURE_SUFFIX
from hearth.making.tunes import Tune, read_tune
from hearth.making.works import FRAMES, PAINTING, Serial, Work, Works
from hearth.site.api.shared.page import Data, Page, written
from hearth.site.words import Words

# Tunes kept read, so each tune's text is read once; a kept text never changes.
TUNES_KEPT_READ = 1024


def written_work(page: Page, work: Work, serial: Serial | None = None) -> Data:
    """Something it wrote, as a list shows it, with which part of `serial` it is;
    its text is asked for by number when opened."""
    detail = part_of(page, work, serial)
    return _written(page, work.id, work.title, work.form, work.made_at, detail)


def written_serial(page: Page, serial: Serial, parts: Sequence[Work]) -> Data:
    """A serial whole, placed by its newest part, opening at its first."""
    detail = page.words.say("works.parts", count=len(parts))
    first, newest = parts[0], parts[-1]
    return _written(page, first.id, serial.title, serial.form, newest.made_at, detail)


def _written(
    page: Page,
    number: int,
    title: str,
    form: str,
    at: datetime,
    detail: str | None,
) -> Data:
    """Something it wrote, as a list shows it."""
    when = page.moment(at)
    return {
        "number": number,
        "title": written(page.said, title),
        "at": when,
        "status": _status_line(page, form, when, detail),
    }


def painted_work(page: Page, work: Work) -> Data:
    """Something it painted, listed by title, its picture opening large with what it
    shows (`about`) for whoever cannot see it."""
    when = page.moment(work.made_at)
    return {
        "title": written(page.said, work.title),
        "at": when,
        "status": _status_line(page, work.form, when),
        "picture": picture_address(work.id),
        "about": written(page.said, work.subject) if work.subject else None,
    }


def played_work(page: Page, work: Work, earlier: Sequence[Work] = ()) -> Data:
    """Something it made up, with a button to play it and its `earlier` versions;
    its notes are asked for by number when played."""
    words = page.words
    when = page.moment(work.made_at)
    detail = _sounded(words, read_tune_once(work.body), work.reworked)
    return {
        "number": work.id,
        "title": written(page.said, work.title),
        "at": when,
        "status": _status_line(page, work.form, when, detail),
        "earlier": [played_work(page, version) for version in earlier],
        "earlierLabel": words.say("tunes.earlier", count=len(earlier))
        if earlier
        else None,
    }


def picture_address(number: int) -> str:
    """Where the picture of the painting `number` is served."""
    return f"/paintings/{number}{PICTURE_SUFFIX}"


def in_frames[T](works: Works, shown: Callable[[Work], T]) -> list[T | None]:
    """The gallery's frames, left to right, each painting as `shown` makes it."""
    hanging = works.shown(PAINTING)
    return [
        shown(hanging[frame]) if frame in hanging else None
        for frame in range(1, FRAMES + 1)
    ]


def works_words(words: Words) -> Data:
    """The words of the popup something it wrote opens in."""
    return {
        key: words.say(f"works.{key}")
        for key in ("opening", "close", "before", "after", "back")
    }


def tune_words(words: Words) -> dict[str, str]:
    """The words of the button a tune plays from: to play it, and to stop it."""
    return {"play": words.say("tunes.play"), "stop": words.say("tunes.stop")}


def _status_line(
    page: Page, form: str, when: dict[str, str], detail: str | None = None
) -> list[object]:
    """The line under the title of something it made, in parts: its form, any
    `detail`, and when."""
    form_said = {"said": written(page.said, form)}
    if detail is None:
        return page.words.parts("works.status", form=form_said, when={"time": when})
    return page.words.parts(
        "works.status_detail", form=form_said, detail=detail, when={"time": when}
    )


def _sounded(words: Words, tune: Tune, reworked: int = 0) -> str:
    """A tune's sounds and length in words, after how many times it was reworked."""
    sound = words.say(f"tunes.sounds.{tune.sound}")
    length = words.say("tunes.length", count=max(1, round(tune.seconds)))
    if tune.under and tune.under_sound not in (None, tune.sound):
        under = words.say(f"tunes.sounds.{tune.under_sound}")
        sounded = words.say("tunes.on_over", sound=sound, under=under, length=length)
    else:
        sounded = words.say("tunes.on", sound=sound, length=length)
    if not reworked:
        return sounded
    return words.say(
        "tunes.reworked_and",
        reworked=words.say("tunes.reworked", count=reworked),
        sounded=sounded,
    )


@functools.lru_cache(maxsize=TUNES_KEPT_READ)
def read_tune_once(body: str) -> Tune:
    """A tune's text, read once; the tune it gives is shared, and never changes."""
    return read_tune(body)[0]


def part_of(page: Page, work: Work, serial: Serial | None) -> str | None:
    """Which part of its serial `work` is, in words, if it is one."""
    if serial is None or work.part is None:
        return None
    title = page.said.text(serial.title)
    return page.words.say("works.part", part=work.part, serial=title)
