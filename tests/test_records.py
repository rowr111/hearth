from dataclasses import fields

from fakes import NOW, TOWN

from hearth.config import DataPaths
from hearth.content import Content
from hearth.records import Records
from hearth.resident.identity import Identity
from hearth.town.clock import ManualClock, TownClock


def test_a_run_opens_every_table(conn, tmp_path):
    clock = TownClock.carry_on(ManualClock(NOW), 1.0)
    resident = Identity("Juniper", "raccoon")
    records = Records.open(conn, DataPaths(tmp_path), Content(TOWN), resident, clock)
    missing = [f.name for f in fields(Records) if getattr(records, f.name) is None]
    assert missing == []
