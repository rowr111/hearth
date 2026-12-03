"""What a tune is (see making.tunes): read from its lines and checked, written back
the one way it is kept, mended, and described for the resident, who cannot hear it."""

from fractions import Fraction

import pytest

from hearth.making.tunes import (
    DEFAULT_SOUND,
    DEFAULT_TEMPO,
    MOST_CHORD,
    MOST_LINES,
    MOST_NOTES,
    MOST_PHRASES,
    MOST_REMARK_CHARS,
    MOST_REMARKS,
    MOST_SECONDS,
    Note,
    Phrase,
    Timed,
    TuneError,
    describe,
    midi,
    read_tune,
    revised,
    timed,
)
from hearth.making.unread import Unread

RAIN = """\
sound bell
under sound piano
tempo 92
# the first phrase, rising
melody E5:1 G5:1 A5:2 rest:1 G5:1 E5:2
melody C5:2 D5:1 E5:1 C5:4
melody E5:1 G5:1 A5:2 rest:1 G5:1 E5:2
under [C3 G3]:4 [A2 E3]:4 [F2 C3]:4 [G2 D3]:4
"""


def whys(text):
    _, unread = read_tune(text)
    return [(line.number, line.why) for line in unread]


def test_a_tune_is_its_sounds_its_tempo_and_its_lines():
    tune, unread = read_tune(RAIN)
    assert unread == []
    assert (tune.sound, tune.under_sound, tune.tempo) == ("bell", "piano", 92)
    assert tune.lines[0] == "# the first phrase, rising"
    assert tune.melody[0].notes[:3] == (
        Note(("E5",), Fraction(1)),
        Note(("G5",), Fraction(1)),
        Note(("A5",), Fraction(2)),
    )
    assert tune.melody[0].notes[3].rest
    [under] = tune.under
    assert under.notes[0] == Note(("C3", "G3"), Fraction(4))
    # 24 beats of melody at 92 a minute.
    assert tune.seconds == pytest.approx(24 * 60 / 92)


def test_it_is_written_back_the_one_way_it_is_kept():
    tune, _ = read_tune(
        "TEMPO 80\nMelody e5:1.5 bb4:1/2 rest:0.25 [c4 e4]:3/4\n  sound Organ  "
    )
    assert tune.text() == (
        "sound organ\ntempo 80\nmelody E5:3/2 Bb4:1/2 rest:1/4 [C4 E4]:3/4"
    )
    # Read again, it is the same tune.
    assert read_tune(tune.text())[0] == tune


def test_without_a_sound_or_a_tempo_it_has_the_usual():
    tune, _ = read_tune("melody C4:1")
    assert (tune.sound, tune.under_sound, tune.tempo) == (
        DEFAULT_SOUND,
        None,
        DEFAULT_TEMPO,
    )
    assert tune.text() == f"sound {DEFAULT_SOUND}\ntempo {DEFAULT_TEMPO}\nmelody C4:1"


def test_a_pitch_is_counted_in_semitones_from_the_middle_c():
    assert midi("C4") == 60
    assert (midi("C#4"), midi("Db4"), midi("B3"), midi("A4")) == (61, 61, 59, 69)
    with pytest.raises(TuneError):
        midi("H4")


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("melody C9:1", "C9 is above C7"),
        ("melody C1:1", "C1 is below C2"),
        ("melody H4:1", "H4 is not a pitch (a letter, # or b, and an octave)"),
        ("melody C4", "C4 needs its length in beats, after a colon"),
        ("melody C4:x", "x is not a length in beats"),
        ("melody C4:9", "a length is from 1/8 to 8 beats"),
        ("melody C4:1/16", "a length is from 1/8 to 8 beats"),
        ("melody C4:0.3", "0.3 beats is not in steps of 1/24"),
        ("melody [C4 E4 G4 B4 D5]:1", f"a chord of 5 is over {MOST_CHORD}"),
        ("melody []:1", "a chord needs its pitches"),
        ("melody", "a melody line needs notes"),
        ("sound kazoo", "a sound is one of piano, organ, bell, pluck, flute"),
        ("tempo 30", "a tempo is from 40 to 200 beats a minute"),
        ("tempo fast", "a tempo is a whole number of beats a minute"),
        (
            "hum along",
            "a line is a melody, an under part, a sound, a tempo or a # remark",
        ),
    ],
)
def test_a_line_that_cannot_be_read_is_told_back_with_why(line, why):
    assert whys(f"melody C4:1\n{line}") == [(2, why)]


def test_each_of_its_sounds_and_its_tempo_is_said_once():
    text = "sound bell\nsound organ\ntempo 90\ntempo 100\nmelody C4:1"
    tune, unread = read_tune(text)
    assert [(line.number, line.why) for line in unread] == [
        (2, "a second sound"),
        (4, "a second tempo"),
    ]
    assert (tune.sound, tune.tempo) == ("bell", 90)


def test_a_tune_with_no_melody_cannot_be_read():
    with pytest.raises(TuneError):
        read_tune("sound bell\nunder C3:4")
    with pytest.raises(TuneError):
        read_tune("melody C9:1")


def test_its_melody_runs_no_longer_than_so_many_seconds():
    # At 60 a minute, a beat is a second.
    long = f"melody C4:{8}\n" * (MOST_SECONDS // 8 + 2)
    tune, unread = read_tune("tempo 60\n" + long)
    assert tune.seconds <= MOST_SECONDS
    assert unread[0].why == f"it would run past {MOST_SECONDS} seconds"


def test_its_under_part_runs_no_longer_than_its_melody():
    tune, unread = read_tune("melody C4:4\nunder C3:2\nunder C3:2\nunder C3:1")
    assert len(tune.under) == 2
    assert [(line.number, line.why) for line in unread] == [
        (4, "the under part would run past the melody")
    ]


def test_it_has_so_many_notes_phrases_and_remarks_at_most():
    many = "melody " + " ".join(["C4:1/8"] * (MOST_NOTES + 1))
    _, unread = read_tune(f"melody C4:1\n{many}")
    assert unread[0].why == f"over {MOST_NOTES} notes"
    phrases = "melody C4:1/8\n" * (MOST_PHRASES + 1)
    tune, unread = read_tune(phrases)
    assert len(tune.melody) == MOST_PHRASES
    assert unread[0].why == f"over {MOST_PHRASES} phrases"
    remarks = "# hm\n" * (MOST_REMARKS + 1)
    tune, unread = read_tune("melody C4:1\n" + remarks)
    assert len(tune.lines) == MOST_REMARKS + 1
    assert unread[0].why == f"over {MOST_REMARKS} remarks"


def test_a_long_remark_is_cut_and_lines_past_so_many_are_not_read():
    tune, _ = read_tune("melody C4:1\n# " + "la " * 100)
    assert len(tune.lines[1]) == MOST_REMARK_CHARS
    text = "melody C4:1\n" + "\n" * MOST_LINES + "melody D4:1"
    tune, unread = read_tune(text)
    assert len(tune.melody) == 1
    assert unread[0].why == f"past the first {MOST_LINES} lines"


def test_a_tune_is_mended_by_its_lines_numbered_and_lines_added():
    tune, _ = read_tune(RAIN)
    mended, unread = revised(
        tune,
        {2: "melody C5:8", 3: "", 4: "tempo 60"},
        "sound flute\nmelody G4:4\nmelody C9:1",
    )
    assert unread == [
        Unread(4, "tempo 60", "a sound or a tempo is added, not changed in a line"),
        Unread(3, "melody C9:1", "C9 is above C7"),
    ]
    assert mended.sound == "flute"
    assert [line.text() for line in mended.melody] == [
        "melody C5:8",
        "melody E5:1 G5:1 A5:2 rest:1 G5:1 E5:2",
        "melody G4:4",
    ]
    # The line its change could not be made to stays as it was.
    assert mended.under == tune.under


def test_a_tempo_added_that_would_make_it_too_long_is_not_taken():
    tune, _ = read_tune("tempo 120\n" + "melody C4:8\n" * 20)
    mended, unread = revised(tune, {}, "tempo 40")
    assert mended.tempo == 120
    assert unread[0].why == f"it would run past {MOST_SECONDS} seconds"
    faster, unread = revised(tune, {}, "tempo 200")
    assert (faster.tempo, unread) == (200, [])


def test_a_tune_mended_to_no_melody_cannot_be_kept():
    tune, _ = read_tune("melody C4:1\n# hm")
    with pytest.raises(TuneError):
        revised(tune, {1: ""}, "")


def test_it_is_described_as_the_resident_takes_it_in():
    tune, _ = read_tune(RAIN)
    assert describe(tune) == [
        (
            "About 16 seconds, at an easy 92 beats a minute: the melody on the bell, "
            "the under part on the piano."
        ),
        (
            "Its melody runs from C5 to A5, within an octave; the under part from F2 "
            "to G3, over an octave, with chords."
        ),
        (
            "Its melody is 3 phrases, in the pattern A B A (the same letter, the same "
            "notes)."
        ),
        "The shape of each phrase: arches, arches, arches.",
        "From note to note: 6 steps, 5 small skips.",
        "Its longest note is 4 beats: C5, in phrase 2. Rests take 2 of its 24 beats.",
    ]


def test_each_note_is_timed_as_it_is_played():
    tune, _ = read_tune(RAIN)
    played = timed(tune)
    # At 92 beats a minute; the melody's notes first, the rest left out.
    beat = 60 / 92
    assert played[:4] == [
        Timed(0, beat, (76,), False),
        Timed(pytest.approx(beat), beat, (79,), False),
        Timed(pytest.approx(2 * beat), 2 * beat, (81,), False),
        Timed(pytest.approx(5 * beat), beat, (79,), False),
    ]
    # The under part from the start, a chord's pitches together.
    under = [note for note in played if note.under]
    assert under[0] == Timed(0, pytest.approx(4 * beat), (48, 55), True)
    assert under[-1].at == pytest.approx(12 * beat)
    # Five notes sounded of the first phrase's six, four of the second's, five of
    # the third's, and the under part's four chords.
    assert len(played) == 5 + 4 + 5 + 4


@pytest.mark.parametrize(
    ("notes", "shape"),
    [
        ("C4:1 E4:1 G4:1", "rises"),
        ("G4:1 E4:1 C4:1", "falls"),
        ("C4:1 G4:1 C4:1", "arches"),
        ("G4:1 C4:1 G4:1", "dips"),
        ("C4:1 C4:1", "stays level"),
        ("C4:1 rest:1", "a single note"),
        ("rest:1", "a rest"),
        # A chord's highest pitch carries it.
        ("[C4 G4]:1 [C4 A4]:1", "rises"),
    ],
)
def test_each_phrase_has_its_shape(notes, shape):
    tune, _ = read_tune(f"melody {notes}")
    assert describe(tune)[3] == f"The shape of each phrase: {shape}."


def test_how_it_moves_from_note_to_note():
    tune, _ = read_tune("melody C4:1 D4:1 F4:1 F4:1 C5:1 C4:1")
    assert describe(tune)[4] == (
        "From note to note: 1 step, 1 small skip, 2 leaps, 1 note repeated. "
        "Its biggest leap is from C5 down to C4."
    )


def test_phrases_past_the_alphabet_still_have_letters():
    lines = "".join(f"melody C4:1/8 C4:{n}/8\n" for n in range(1, 31))
    tune, _ = read_tune("tempo 200\n" + lines)
    said = describe(tune)[2]
    assert said.startswith("Its melody is 30 phrases, each different")
    assert Phrase("melody", ()).beats == 0


def test_a_long_tune_is_told_in_minutes_and_rests_alone_are_said_so():
    tune, _ = read_tune("tempo 60\nmelody C4:8 C4:8 C4:8 C4:8 C4:8 C4:8 C4:8 C4:8")
    assert describe(tune)[0].startswith("About 1 minute 4 seconds, at a gentle 60")
    tune, _ = read_tune("melody C4:4\nunder rest:4")
    assert describe(tune)[1] == (
        "Its melody runs on C4 alone; the under part is only rests."
    )
    assert describe(tune)[5] == "Its longest note is 4 beats: C4, in phrase 1."
