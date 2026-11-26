from datetime import date, datetime

from hearth.diary import Diary


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


def test_an_entry_is_written_to_the_day_s_file_and_reads_back(tmp_path):
    diary = Diary(tmp_path / "diary")
    written = diary.write(local(2026, 11, 27, 21, 30), "Today I mended the lamp.\n")
    path = tmp_path / "diary" / "2026" / "2026-11-27.txt"
    assert (
        path.read_text(encoding="utf-8")
        == "--- 21:30 ---\nToday I mended the lamp.\n\n"
    )
    assert diary.entries_on(date(2026, 11, 27)) == [written]
    assert written.text == "Today I mended the lamp."


def test_several_entries_in_a_day_keep_their_order(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 27, 9), "Morning.")
    diary.write(local(2026, 11, 27, 21), "Evening.\n\nA second paragraph.")
    entries = diary.entries_on(date(2026, 11, 27))
    assert [entry.text for entry in entries] == [
        "Morning.",
        "Evening.\n\nA second paragraph.",
    ]
    assert [entry.at.hour for entry in entries] == [9, 21]


def test_a_line_that_looks_like_a_heading_stays_part_of_its_entry(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 27, 9), "I wrote this:\n--- 12:00 ---\nhow odd")
    [entry] = diary.entries_on(date(2026, 11, 27))
    assert entry.at.hour == 9
    assert "how odd" in entry.text


def test_recent_entries_come_from_across_days_oldest_first(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 25, 20), "Tuesday.")
    diary.write(local(2026, 11, 26, 20), "Wednesday.")
    diary.write(local(2026, 11, 27, 9), "Thursday morning.")
    diary.write(local(2026, 11, 27, 20), "Thursday evening.")
    assert [e.text for e in diary.recent(3)] == [
        "Wednesday.",
        "Thursday morning.",
        "Thursday evening.",
    ]
    assert [e.text for e in diary.recent(5, before=date(2026, 11, 27))] == [
        "Tuesday.",
        "Wednesday.",
    ]


def test_an_empty_diary_has_no_entries(tmp_path):
    diary = Diary(tmp_path / "diary")
    assert diary.entries_on(date(2026, 11, 27)) == []
    assert diary.recent(3) == []


def test_letters_with_accents_survive(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 27, 9), "A café by the stream, déjà vu.")
    [entry] = diary.entries_on(date(2026, 11, 27))
    assert entry.text == "A café by the stream, déjà vu."
