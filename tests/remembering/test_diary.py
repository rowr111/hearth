import random
from datetime import UTC, date, datetime, timedelta

from hearth.remembering.diary import Diary
from hearth.town.clock import day_of


def local(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute).astimezone()


def test_an_entry_is_written_to_the_day_s_file_and_reads_back(tmp_path):
    diary = Diary(tmp_path / "diary")
    written = diary.write(local(2026, 11, 27, 21, 30), "Today I mended the lamp.\n")
    path = tmp_path / "diary" / "2026" / f"day-{day_of(date(2026, 11, 27)):04d}.txt"
    real = local(2026, 11, 27, 21, 30).astimezone(UTC)
    assert path.read_text(encoding="utf-8") == (
        f"--- 21:30 (written {real:%Y-%m-%d %H:%M} UTC) ---\nToday I mended the lamp.\n\n"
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


E_ACUTE = "\N{LATIN SMALL LETTER E WITH ACUTE}"
A_GRAVE = "\N{LATIN SMALL LETTER A WITH GRAVE}"
NEKO = "\N{CJK UNIFIED IDEOGRAPH-732B}"  # cat
GA = "\N{HIRAGANA LETTER GA}"
IRU = "\N{HIRAGANA LETTER I}\N{HIRAGANA LETTER RU}"
MARU = "\N{IDEOGRAPHIC FULL STOP}"


def test_letters_with_accents_survive(tmp_path):
    diary = Diary(tmp_path)
    text = (
        f"A caf{E_ACUTE} by the stream, d{E_ACUTE}j{A_GRAVE} vu. {NEKO}{GA}{IRU}{MARU}"
    )
    diary.write(local(2026, 11, 27, 9), text)
    [entry] = diary.entries_on(date(2026, 11, 27))
    assert entry.text == text


def test_which_days_have_entries(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 27, 9), "Thursday.")
    diary.write(local(2026, 11, 25, 9), "Tuesday.")
    assert diary.days() == [date(2026, 11, 25), date(2026, 11, 27)]
    assert diary.has_entries_before(date(2026, 11, 27))
    assert not diary.has_entries_before(date(2026, 11, 25))


def test_rereading_prefers_this_day_last_year(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2025, 11, 27, 20), "A year ago today.")
    diary.write(local(2026, 11, 20, 20), "Last week.")
    for seed in range(5):
        entry = diary.pick_to_reread(date(2026, 11, 27), random.Random(seed))
        assert entry.text == "A year ago today."


def test_this_day_last_year_is_the_town_s_not_the_calendar_s(tmp_path):
    # Town day 366, the first of its second year, is the last day of 2000 (a leap
    # year); a year before it is town day 1.
    diary = Diary(tmp_path)
    diary.write(local(2000, 1, 1, 20), "My first day here.")
    diary.write(local(2000, 12, 20, 20), "Last week.")
    for seed in range(5):
        entry = diary.pick_to_reread(date(2000, 12, 31), random.Random(seed))
        assert entry.text == "My first day here."


def test_otherwise_rereading_picks_an_earlier_day(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 20, 20), "Last week.")
    diary.write(local(2026, 11, 27, 9), "Today.")
    entry = diary.pick_to_reread(date(2026, 11, 27), random.Random(1))
    assert entry.text == "Last week."


def test_nothing_to_reread_without_earlier_days(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 27, 9), "Today.")
    assert diary.pick_to_reread(date(2026, 11, 27), random.Random(1)) is None


def test_otherwise_rereading_prefers_an_entry_about_something_it_is_into(tmp_path):
    diary = Diary(tmp_path)
    diary.write(local(2026, 11, 20, 20), "Rain all day.")
    diary.write(local(2026, 11, 21, 20), "I oiled the old clocks in the workshop.")
    diary.write(local(2026, 11, 22, 20), "A quiet evening.")
    for seed in range(5):
        entry = diary.pick_to_reread(
            date(2026, 11, 27), random.Random(seed), interests=["old clocks", "kites"]
        )
        assert entry.text == "I oiled the old clocks in the workshop."
    entry = diary.pick_to_reread(date(2026, 11, 27), random.Random(1), ["kites"])
    assert entry is not None  # nothing about kites: any earlier day will do


def test_rereading_looks_through_the_folder_once_however_many_days(tmp_path):
    diary = Diary(tmp_path)
    for day in range(1, 21):
        diary.write(local(2026, 11, day, 20), f"Day {day}, nothing much.")
    looked = []
    files = diary._files

    def looking():
        looked.append(1)
        return files()

    diary._files = looking
    diary.pick_to_reread(date(2026, 11, 27), random.Random(1), ["old clocks"])
    assert len(looked) == 1


def test_a_day_s_file_is_named_by_its_town_day_in_its_real_year(tmp_path):
    def a_year_later(moment):
        return moment.replace(year=moment.year + 1)

    diary = Diary(tmp_path / "diary", real_time=a_year_later)
    diary.write(local(2000, 1, 12, 9), "Day twelve.")
    assert (tmp_path / "diary" / "2001" / "day-0012.txt").is_file()
    assert [e.text for e in diary.entries_on(date(2000, 1, 12))] == ["Day twelve."]


def test_an_entry_written_after_midnight_belongs_to_the_day_before(tmp_path):
    diary = Diary(tmp_path / "diary")
    late = diary.write(local(2026, 11, 28, 1, 15), "Still up.")
    assert diary.entries_on(date(2026, 11, 27)) == [late]
    assert late.at == local(2026, 11, 28, 1, 15)
    assert diary.entries_on(date(2026, 11, 28)) == []


def test_each_entry_keeps_the_real_moment_it_was_written(tmp_path):
    def six_hours_on(moment):
        return moment + timedelta(hours=6)

    diary = Diary(tmp_path / "diary", real_time=six_hours_on)
    at = local(2026, 11, 27, 9, 40)
    written = diary.write(at, "A real time too.")
    assert written.written == (at + timedelta(hours=6)).astimezone(UTC)
    assert diary.entries_on(date(2026, 11, 27)) == [written]


def test_an_entry_from_before_real_times_were_kept_still_reads_back(tmp_path):
    folder = tmp_path / "diary" / "2026"
    folder.mkdir(parents=True)
    name = f"day-{day_of(date(2026, 11, 27)):04d}.txt"
    (folder / name).write_text("--- 09:40 ---\nAn old one.\n\n", encoding="utf-8")
    [entry] = Diary(tmp_path / "diary").entries_on(date(2026, 11, 27))
    assert (entry.text, entry.written) == ("An old one.", None)
