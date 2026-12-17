"""A tune's notes, asked for by its number when it is played, so the lists stay
small. A version never changes, so the front door keeps each once."""

from hearth.making.tunes import timed
from hearth.making.works import MUSIC, Works
from hearth.site.api.shared.page import Data
from hearth.site.api.shared.works import read_tune_once


def tune_notes(works: Works, number: int) -> Data | None:
    """What the player needs of the tune `number`: its sounds, length and timed
    notes; None if it is none of its tunes."""
    work = works.work(number)
    if work is None or work.kind != MUSIC:
        return None
    tune = read_tune_once(work.body)
    return {
        "sound": tune.sound,
        "underSound": tune.under_sound or tune.sound,
        "seconds": round(tune.seconds, 3),
        "notes": [
            {
                "at": round(note.at, 3),
                "seconds": round(note.seconds, 3),
                "pitches": list(note.pitches),
                "under": note.under,
            }
            for note in timed(tune)
        ],
    }
