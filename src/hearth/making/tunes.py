"""Making up tunes at the workshop's keyboard: what a tune is, how it is read and
checked, mended, and described, so the resident, who cannot hear, can take in what it
played.

A tune is written as plain text, a line at a time:

    sound bell
    under sound piano
    tempo 92
    # the first phrase, rising
    melody E5:1 G5:1 A5:2 rest:1 G5:1 E5:2
    melody C5:2 D5:1 E5:1 C5:4
    under [C3 G3]:4 [A2 E3]:4 [F2 C3]:4 [G2 D3]:4

`sound` is which of the keyboard's SOUNDS it plays on (DEFAULT_SOUND unless it
says), and `under sound` the under part's, if that is another; `tempo` is how many
beats a minute (SLOWEST to FASTEST, DEFAULT_TEMPO unless it says); each at most once.
Each `melody` line is a phrase of the melody, played in order, and each `under` line
a phrase of the part played under it, from the start, at the same time. A phrase is
its notes in order, each a pitch and how many beats it lasts, after a colon: a pitch
is a letter, A to G, a sharp (#) or a flat (b) if it has one, and its octave, from
LOWEST to HIGHEST (C4 is the middle C); `rest` is a rest, and a chord is its pitches
in brackets, at most MOST_CHORD. A length is a whole number of beats, a fraction or
a decimal (1, 1/2, 1.5, 1/3), from SHORTEST to LONGEST, in steps of LENGTH_STEP. A
line beginning with # is a remark to itself, kept with the tune but never played.

Reading a tune (read_tune) keeps every line it can, and says which it could not, and
why, so the resident can be shown and mend them; within limits kept here, in code,
whatever it writes: at most MOST_NOTES notes, rests and chords in all, its melody at
most MOST_SECONDS long at its tempo, its under part no longer than its melody, and
at most MOST_PHRASES phrases and MOST_REMARKS remarks. What is kept is written back
the same way, the one way each line is written (Tune.text), and played from that
alone, in the browser, each note timed here first (timed). Nothing it writes is ever
run.

The resident cannot hear, so it takes a tune in as its notes, and as a plain
description worked out here (describe): how long it lasts and at what pace, on which
sounds, how high and low it goes, which phrases are the same, the shape of each, how
it moves from note to note, and its longest notes. No way of playing is asked of it:
its sounds, its tempo and its notes are its own.

Some limits are on making up tunes itself, also kept here: at most MOST_A_DAY goes
at the keyboard in a real day, and one in a town day (see making.works'
room_to_play), kept or not, as each costs; a tune may be reworked at most
MOST_REWORKINGS times, a new version each time (see making.works' tune), never the
same tune on two goes running (see making.works' to_rework); and the gallery's
jukebox holds at most IN_JUKEBOX tunes, the rest kept in the record crate beside it
(see making.works' put_up).
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from typing import Literal

from hearth.making.unread import Unread, numbered_lines
from hearth.words import count_of

# The keyboard's sounds, and the one played unless the tune says.
type Sound = Literal["piano", "organ", "bell", "pluck", "flute"]
SOUNDS: tuple[Sound, ...] = ("piano", "organ", "bell", "pluck", "flute")
DEFAULT_SOUND: Sound = "piano"
# How many beats a minute: at least, at most, and unless the tune says.
SLOWEST = 40
FASTEST = 200
DEFAULT_TEMPO = 100
# The lowest and highest pitches, and the most pitches in a chord.
LOWEST = "C2"
HIGHEST = "C7"
MOST_CHORD = 4
# How long a note or a rest lasts, in beats: at least, at most, and the step it
# keeps to (a 24th of a beat, so halves, thirds, quarters, sixths and eighths).
SHORTEST = Fraction(1, 8)
LONGEST = Fraction(8)
LENGTH_STEP = Fraction(1, 24)
# The most notes (a rest or a chord each one), phrases, remarks to itself and lines
# of a tune, how long a remark is kept, and the most its melody lasts, in seconds.
MOST_NOTES = 400
MOST_PHRASES = 60
MOST_REMARKS = 40
MOST_REMARK_CHARS = 100
MOST_LINES = MOST_PHRASES + MOST_REMARKS + 3
MOST_SECONDS = 90

MOST_A_DAY = 3
MOST_REWORKINGS = 5
IN_JUKEBOX = 20

# The parts of a tune, and a rest as it is written.
type Part = Literal["melody", "under"]
MELODY: Part = "melody"
UNDER: Part = "under"
REST = "rest"

# The tempo, as the description puts it: the first word whose beats a minute it is
# under, or the last.
PACES = ((60, "a slow"), (90, "a gentle"), (120, "an easy"), (150, "a lively"))
FASTEST_PACE = "a quick"
# How far apart two pitches next to each other are, in semitones, at most, to be a
# step, or a small skip; any further is a leap.
STEP = 2
SKIP = 4

_PITCH = re.compile(r"([A-G])([#b]?)(-?\d+)")
_LETTERS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_NOTE = re.compile(r"\[[^\]]*\]:\S*|\S+")


class TuneError(ValueError):
    """A tune, or a line of one, that cannot be read: why, in a few words."""


def midi(pitch: str) -> int:
    """A pitch's number, by MIDI's count of semitones (C4, the middle C, is 60).
    Raises TuneError for one that is not a pitch."""
    match = _PITCH.fullmatch(pitch)
    if match is None:
        raise TuneError(f"{pitch} is not a pitch (a letter, # or b, and an octave)")
    letter, accidental, octave = match.groups()
    shift = {"#": 1, "b": -1}.get(accidental, 0)
    return 12 * (int(octave) + 1) + _LETTERS[letter] + shift


@dataclass(frozen=True, slots=True)
class Note:
    """A note, a chord or a rest: its pitches (none, for a rest), each as it was
    written ("C#4"), and how many beats it lasts."""

    pitches: tuple[str, ...]
    beats: Fraction

    @property
    def rest(self) -> bool:
        return not self.pitches

    @property
    def top(self) -> str | None:
        """Its highest pitch, which carries a melody; None for a rest."""
        return max(self.pitches, key=midi) if self.pitches else None

    def text(self) -> str:
        if not self.pitches:
            sounded = REST
        elif len(self.pitches) == 1:
            sounded = self.pitches[0]
        else:
            sounded = f"[{' '.join(self.pitches)}]"
        return f"{sounded}:{_length(self.beats)}"


@dataclass(frozen=True, slots=True)
class Phrase:
    """A line of a tune's notes, in its part (MELODY or UNDER)."""

    part: Part
    notes: tuple[Note, ...]

    @property
    def beats(self) -> Fraction:
        return sum((note.beats for note in self.notes), Fraction(0))

    def text(self) -> str:
        return f"{self.part} {' '.join(note.text() for note in self.notes)}"


@dataclass(frozen=True, slots=True)
class Tune:
    """A tune: its sound, its under part's if that is another, its tempo, and its
    lines in order, each a phrase or a remark to itself (a str, its # included)."""

    sound: Sound
    under_sound: Sound | None
    tempo: int
    lines: tuple[Phrase | str, ...]

    @property
    def melody(self) -> tuple[Phrase, ...]:
        return self._phrases(MELODY)

    @property
    def under(self) -> tuple[Phrase, ...]:
        return self._phrases(UNDER)

    @property
    def seconds(self) -> float:
        """How long it lasts: its melody, which its under part is no longer than."""
        return _seconds(_beats(self.melody), self.tempo)

    def text(self) -> str:
        """The tune as it is kept: its sounds and tempo, then each line in order."""
        lines = [f"sound {self.sound}"]
        if self.under_sound is not None:
            lines.append(f"under sound {self.under_sound}")
        lines.append(f"tempo {self.tempo}")
        lines += [line if isinstance(line, str) else line.text() for line in self.lines]
        return "\n".join(lines)

    def _phrases(self, part: Part) -> tuple[Phrase, ...]:
        return tuple(
            line
            for line in self.lines
            if isinstance(line, Phrase) and line.part == part
        )


@dataclass(frozen=True, slots=True)
class Timed:
    """A note or a chord of a tune as it is played: when it starts and how long it
    lasts, in seconds from the tune's start, its pitches as MIDI numbers (see midi),
    and whether it is in the under part."""

    at: float
    seconds: float
    pitches: tuple[int, ...]
    under: bool


@dataclass(frozen=True, slots=True)
class _Settings:
    """What a tune's text says of its sounds and tempo, each None if it does not."""

    sound: Sound | None = None
    under_sound: Sound | None = None
    tempo: int | None = None


def read_tune(text: str) -> tuple[Tune, list[Unread]]:
    """A tune from its text, and each line of it that could not be read, and why.
    Raises TuneError if it has no melody that could be read."""
    settings, numbered, unread = _read_lines(text)
    tempo = settings.tempo or DEFAULT_TEMPO
    lines, over = _within_limits(numbered, tempo)
    tune = Tune(
        settings.sound or DEFAULT_SOUND,
        settings.under_sound,
        tempo,
        tuple(lines),
    )
    if not tune.melody:
        raise TuneError(
            "A tune needs a melody with at least one note that can be read."
        )
    return tune, sorted(unread + over, key=lambda line: line.number)


def revised(
    tune: Tune, changes: Mapping[int, str], add: str
) -> tuple[Tune, list[Unread]]:
    """`tune` mended: each of its lines numbered in `changes` (counting from 1, as
    Tune.lines are, its sounds and tempo not counted) changed in its place to what
    `changes` says it becomes, or taken out if that is empty; and the lines of `add`
    played after all the rest, a sound or a tempo among them changing the tune's.
    With each line that could not be read, or kept, and why: a change by the number
    of the line it was to change (which then stays as it was), and an added line
    numbered as in `add`. A tempo that would leave its melody over MOST_SECONDS long
    is not taken. Raises TuneError if no melody would be left."""
    unread: list[Unread] = []
    kept: list[tuple[int, Phrase | str]] = []
    for number, line in enumerate(tune.lines, start=1):
        if number not in changes:
            kept.append((number, line))
            continue
        becomes = changes[number].strip()
        if not becomes:
            continue
        try:
            changed = _read_line(becomes)
            if isinstance(changed, _Settings):
                raise TuneError("a sound or a tempo is added, not changed in a line")
            kept.append((number, changed))
        except TuneError as error:
            unread.append(Unread(number, becomes, str(error)))
            kept.append((number, line))
    settings, added, added_unread = _read_lines(add)
    tempo = tune.tempo
    if settings.tempo is not None:
        melody = [line for _, line in kept if _is_part(line, MELODY)]
        if _seconds(_beats(melody), settings.tempo) > MOST_SECONDS:
            unread.append(
                Unread(
                    _setting_line(add, "tempo"),
                    f"tempo {settings.tempo}",
                    f"it would run past {MOST_SECONDS} seconds",
                )
            )
        else:
            tempo = settings.tempo
    # The tune's own lines are kept first, then what is added, each within the
    # limits; an added line is told back by its number in `add`.
    lines, over = _within_limits(kept + added, tempo)
    mended = Tune(
        settings.sound or tune.sound,
        settings.under_sound or tune.under_sound,
        tempo,
        tuple(lines),
    )
    if not mended.melody:
        raise TuneError(
            "A tune needs a melody with at least one note that can be read."
        )
    return mended, unread + added_unread + over


def describe(tune: Tune) -> list[str]:
    """A tune as the resident takes it in, as it cannot hear it: a few plain lines
    on how long it lasts and at what pace, on which sounds, how high and low it goes,
    which of its phrases are the same and the shape of each, how it moves from note
    to note, and its longest notes."""
    lines = [_how_long(tune), _how_high(tune)]
    melody = tune.melody
    lines.append(_phrases_alike(melody))
    lines.append("The shape of each phrase: " + ", ".join(map(_shape, melody)) + ".")
    lines.append(_moves(melody))
    lines.append(_longest(melody))
    return lines


def timed(tune: Tune) -> list[Timed]:
    """Each note and chord of `tune` as it is played: the melody's, then the under
    part's, each part from the start. Rests are left out, as nothing sounds."""
    played = []
    for part in (tune.melody, tune.under):
        beat = Fraction(0)
        for phrase in part:
            for note in phrase.notes:
                if not note.rest:
                    played.append(
                        Timed(
                            _seconds(beat, tune.tempo),
                            _seconds(note.beats, tune.tempo),
                            tuple(midi(pitch) for pitch in note.pitches),
                            phrase.part == UNDER,
                        )
                    )
                beat += note.beats
    return played


def _read_lines(
    text: str,
) -> tuple[_Settings, list[tuple[int, Phrase | str]], list[Unread]]:
    """What `text` says of the sounds and tempo, its lines that could be read, each
    by its number, and each that could not, and why."""
    settings = _Settings()
    lines: list[tuple[int, Phrase | str]] = []
    unread: list[Unread] = []
    within, past = numbered_lines(text, MOST_LINES)
    for number, line in within:
        try:
            read = _read_line(line)
            if isinstance(read, _Settings):
                settings = _settled(settings, read)
            else:
                lines.append((number, read))
        except TuneError as error:
            unread.append(Unread(number, line, str(error)))
    return settings, lines, unread + past


def _read_line(line: str) -> Phrase | str | _Settings:
    """One line: a phrase, a remark to itself (its # and all, cut to
    MOST_REMARK_CHARS), or a sound or a tempo. Raises TuneError, with why, if it
    cannot be read."""
    if line.startswith("#"):
        return line[:MOST_REMARK_CHARS]
    words = line.split()
    first = words[0].lower()
    if first == UNDER and len(words) > 1 and words[1].lower() == "sound":
        return _Settings(under_sound=_sound(words[2:]))
    if first == "sound":
        return _Settings(sound=_sound(words[1:]))
    if first == "tempo":
        return _Settings(tempo=_tempo(words[1:]))
    if first not in (MELODY, UNDER):
        raise TuneError(
            "a line is a melody, an under part, a sound, a tempo or a # remark"
        )
    notes = _NOTE.findall(line[len(words[0]) :])
    if not notes:
        raise TuneError(f"a {first} line needs notes")
    return Phrase(first, tuple(_note(note) for note in notes))


def _settled(settings: _Settings, read: _Settings) -> _Settings:
    """`settings` with what `read` says too; raises TuneError for one said twice."""
    if read.sound is not None:
        if settings.sound is not None:
            raise TuneError("a second sound")
        return _Settings(read.sound, settings.under_sound, settings.tempo)
    if read.under_sound is not None:
        if settings.under_sound is not None:
            raise TuneError("a second under sound")
        return _Settings(settings.sound, read.under_sound, settings.tempo)
    if settings.tempo is not None:
        raise TuneError("a second tempo")
    return _Settings(settings.sound, settings.under_sound, read.tempo)


def _sound(words: Sequence[str]) -> Sound:
    if len(words) != 1 or words[0].lower() not in SOUNDS:
        raise TuneError(f"a sound is one of {', '.join(SOUNDS)}")
    return words[0].lower()


def _tempo(words: Sequence[str]) -> int:
    if len(words) != 1 or not words[0].isdigit():
        raise TuneError("a tempo is a whole number of beats a minute")
    tempo = int(words[0])
    if not SLOWEST <= tempo <= FASTEST:
        raise TuneError(f"a tempo is from {SLOWEST} to {FASTEST} beats a minute")
    return tempo


def _note(word: str) -> Note:
    """A note, a chord or a rest, and its length, as written ("E5:1"). Raises
    TuneError, with why, if it cannot be read."""
    sounded, colon, length = word.rpartition(":")
    if not colon:
        raise TuneError(f"{word} needs its length in beats, after a colon")
    beats = _beats_of(length)
    if sounded.lower() == REST:
        return Note((), beats)
    if sounded.startswith("[") and sounded.endswith("]"):
        pitches = tuple(sounded[1:-1].split())
        if not pitches:
            raise TuneError("a chord needs its pitches")
        if len(pitches) > MOST_CHORD:
            raise TuneError(f"a chord of {len(pitches)} is over {MOST_CHORD}")
    else:
        pitches = (sounded,)
    # A pitch's letter may be written small; it is kept as a capital.
    pitches = tuple(pitch[:1].upper() + pitch[1:] for pitch in pitches)
    for pitch in pitches:
        number = midi(pitch)
        if number < midi(LOWEST):
            raise TuneError(f"{pitch} is below {LOWEST}")
        if number > midi(HIGHEST):
            raise TuneError(f"{pitch} is above {HIGHEST}")
    return Note(pitches, beats)


def _beats_of(length: str) -> Fraction:
    try:
        beats = Fraction(length)
    except ValueError, ZeroDivisionError:
        raise TuneError(f"{length} is not a length in beats") from None
    if not SHORTEST <= beats <= LONGEST:
        raise TuneError(f"a length is from {_length(SHORTEST)} to {LONGEST} beats")
    if beats % LENGTH_STEP:
        raise TuneError(f"{length} beats is not in steps of {_length(LENGTH_STEP)}")
    return beats


def _within_limits(
    numbered: Sequence[tuple[int, Phrase | str]], tempo: int
) -> tuple[list[Phrase | str], list[Unread]]:
    """The lines kept within the limits, in order, and each that was not, and why,
    by the number `numbered` gives it: the melody and the remarks first, then the
    under part, as long as the melody kept."""
    keep: dict[int, Phrase | str] = {}
    unread: list[Unread] = []
    notes = phrases = remarks = 0
    melody_beats = Fraction(0)
    for at, (number, line) in enumerate(numbered):
        if isinstance(line, str):
            if remarks >= MOST_REMARKS:
                unread.append(Unread(number, line, f"over {MOST_REMARKS} remarks"))
                continue
            remarks += 1
            keep[at] = line
            continue
        if line.part != MELODY:
            continue
        why = _over(line, notes, phrases)
        if why is None and _seconds(melody_beats + line.beats, tempo) > MOST_SECONDS:
            why = f"it would run past {MOST_SECONDS} seconds"
        if why is not None:
            unread.append(Unread(number, line.text(), why))
            continue
        notes, phrases = notes + len(line.notes), phrases + 1
        melody_beats += line.beats
        keep[at] = line
    under_beats = Fraction(0)
    for at, (number, line) in enumerate(numbered):
        if isinstance(line, str) or line.part != UNDER:
            continue
        why = _over(line, notes, phrases)
        if why is None and under_beats + line.beats > melody_beats:
            why = "the under part would run past the melody"
        if why is not None:
            unread.append(Unread(number, line.text(), why))
            continue
        notes, phrases = notes + len(line.notes), phrases + 1
        under_beats += line.beats
        keep[at] = line
    return [keep[at] for at in sorted(keep)], unread


def _over(phrase: Phrase, notes: int, phrases: int) -> str | None:
    """Why `phrase` cannot be kept after `notes` notes and `phrases` phrases, if it
    cannot."""
    if phrases >= MOST_PHRASES:
        return f"over {MOST_PHRASES} phrases"
    if notes + len(phrase.notes) > MOST_NOTES:
        return f"over {MOST_NOTES} notes"
    return None


def _is_part(line: Phrase | str, part: Part) -> bool:
    return isinstance(line, Phrase) and line.part == part


def _setting_line(text: str, word: str) -> int:
    """The number of the line of `text` that sets `word` (a tempo, say)."""
    for number, line in enumerate(text.splitlines(), start=1):
        if line.strip().lower().startswith(word):
            return number
    return 0


def _beats(phrases: Sequence[Phrase | str]) -> Fraction:
    return sum(
        (line.beats for line in phrases if isinstance(line, Phrase)), Fraction(0)
    )


def _seconds(beats: Fraction, tempo: int) -> float:
    return float(beats) * 60 / tempo


def _length(beats: Fraction) -> str:
    """A length as it is written back: a whole number, or a fraction ("3/2")."""
    return str(beats.numerator) if beats.denominator == 1 else str(beats)


# --- Describing a tune --------------------------------------------------------------


def _how_long(tune: Tune) -> str:
    seconds = round(tune.seconds)
    minutes, rest = divmod(seconds, 60)
    if minutes:
        took = count_of(minutes, "minute", "minutes")
        took += f" {count_of(rest, 'second', 'seconds')}" if rest else ""
    else:
        took = count_of(seconds, "second", "seconds")
    pace = next((word for most, word in PACES if tune.tempo < most), FASTEST_PACE)
    said = f"About {took}, at {pace} {tune.tempo} beats a minute: "
    if not tune.under:
        return said + f"the melody on the {tune.sound}, with nothing under it."
    under = tune.under_sound or tune.sound
    return said + f"the melody on the {tune.sound}, the under part on the {under}."


def _how_high(tune: Tune) -> str:
    said = f"Its melody runs {_span(tune.melody)}"
    if not tune.under:
        return said + "."
    if all(note.rest for line in tune.under for note in line.notes):
        return said + "; the under part is only rests."
    chords = any(len(note.pitches) > 1 for line in tune.under for note in line.notes)
    how = "with chords" if chords else "in single notes"
    return said + f"; the under part {_span(tune.under)}, {how}."


def _span(phrases: Sequence[Phrase]) -> str:
    pitches = [
        pitch for line in phrases for note in line.notes for pitch in note.pitches
    ]
    if not pitches:
        return "with no notes, only rests"
    low, high = min(pitches, key=midi), max(pitches, key=midi)
    if low == high:
        return f"on {low} alone"
    apart = midi(high) - midi(low)
    if apart < 12:
        within = "within an octave"
    elif apart == 12:
        within = "an octave"
    elif apart < 24:
        within = "over an octave"
    elif apart == 24:
        within = "two octaves"
    else:
        within = "over two octaves"
    return f"from {low} to {high}, {within}"


def _phrases_alike(melody: Sequence[Phrase]) -> str:
    """How many phrases its melody has, and which are the same, as letters."""
    if len(melody) == 1:
        return "Its melody is one phrase."
    letters: dict[tuple[Note, ...], str] = {}
    for line in melody:
        letters.setdefault(line.notes, _letter(len(letters)))
    pattern = " ".join(letters[line.notes] for line in melody)
    said = f"Its melody is {len(melody)} phrases, "
    if len(letters) == len(melody):
        return said + "each different."
    return said + f"in the pattern {pattern} (the same letter, the same notes)."


def _letter(number: int) -> str:
    """The `number`th phrase's letter, from 0: A to Z, then AA, AB and on."""
    first, last = divmod(number, 26)
    return (chr(ord("A") + first - 1) if first else "") + chr(ord("A") + last)


def _shape(phrase: Phrase) -> str:
    """How a phrase goes: rises, falls, arches, dips or stays level."""
    heights = [midi(note.top) for note in phrase.notes if note.top is not None]
    if len(heights) < 2:
        return "a single note" if heights else "a rest"
    first, last = heights[0], heights[-1]
    if max(heights) > max(first, last):
        return "arches"
    if min(heights) < min(first, last):
        return "dips"
    if last > first:
        return "rises"
    if last < first:
        return "falls"
    return "stays level"


def _moves(melody: Sequence[Phrase]) -> str:
    """How its melody moves from note to note: steps, small skips, leaps (and the
    biggest of them) and notes repeated, within each phrase."""
    steps = skips = leaps = repeats = 0
    biggest: tuple[int, str, str] | None = None
    for line in melody:
        tops = [note.top for note in line.notes if note.top is not None]
        for before, after in pairwise(tops):
            apart = abs(midi(after) - midi(before))
            if apart == 0:
                repeats += 1
            elif apart <= STEP:
                steps += 1
            elif apart <= SKIP:
                skips += 1
            else:
                leaps += 1
                if biggest is None or apart > biggest[0]:
                    biggest = (apart, before, after)
    if not steps + skips + leaps + repeats:
        return "It does not move from note to note."
    counted = [
        (steps, "step", "steps"),
        (skips, "small skip", "small skips"),
        (leaps, "leap", "leaps"),
        (repeats, "note repeated", "notes repeated"),
    ]
    told = [count_of(n, one, many) for n, one, many in counted if n]
    said = "From note to note: " + ", ".join(told) + "."
    if biggest is not None:
        _, before, after = biggest
        way = "up" if midi(after) > midi(before) else "down"
        said += f" Its biggest leap is from {before} {way} to {after}."
    return said


def _longest(melody: Sequence[Phrase]) -> str:
    """Its melody's longest note, how many there are that long, and where the first
    is; and how much of it is rests."""
    sounded = [
        (number, note)
        for number, line in enumerate(melody, start=1)
        for note in line.notes
        if not note.rest
    ]
    if not sounded:
        return "It is all rests."
    longest = max(note.beats for _, note in sounded)
    at = [(number, note) for number, note in sounded if note.beats == longest]
    number, note = at[0]
    beats = f"{_length(longest)} beat{'s' if longest != 1 else ''}"
    where = f"{note.text().split(':')[0]}, in phrase {number}"
    said = f"Its longest notes are {beats}: {len(at)}, the first {where}."
    if len(at) == 1:
        said = f"Its longest note is {beats}: {where}."
    rests = sum(
        (note.beats for line in melody for note in line.notes if note.rest),
        Fraction(0),
    )
    if rests:
        whole = _beats(melody)
        said += f" Rests take {_length(rests)} of its {_length(whole)} beats."
    return said
