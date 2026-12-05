from __future__ import annotations

from io import BytesIO

import pytest
from leltariv_contracts.assets import AssetUpdate
from leltariv_infrastructure.db.models import AppUser, InventoryPeriod, InventorySession
from leltariv_server.api.asset_edits import update_asset
from leltariv_server.api.periods import get_overview, get_report
from leltariv_server.services.report_xlsx import SHEETS
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from tests import test_db_rules
from tests.test_db_rules import NOW, asset, close, period, scanner, zone

TEST_DATABASE_URL = test_db_rules.TEST_DATABASE_URL
db = test_db_rules.db
user = test_db_rules.user

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL nincs beállítva")


def report_values(
    db: Session, user: AppUser, current: InventoryPeriod, zone_code: str
) -> dict[str, list[tuple[object, ...]]]:
    response = get_report(current.id, zone_code, user, db)
    disposition = response.headers["content-disposition"]
    assert disposition.endswith(f"leltari-riport-{current.year}-{zone_code}.xlsx")
    workbook = load_workbook(BytesIO(bytes(response.body)))
    return {ws.title: list(ws.iter_rows(values_only=True)) for ws in workbook.worksheets}


def test_overview(db: Session, user: AppUser) -> None:
    here, other = zone(db), zone(db)
    current = period(db)
    work = InventorySession(period_id=current.id, zone_id=here.id, started_at=NOW)
    db.add(work)
    db.flush()
    chair, _desk, _lamp = asset(db, here), asset(db, here), asset(db, other)

    def zones() -> dict[str, tuple[int, int, bool]]:
        overview = get_overview(current.id, user, db)
        return {
            z.zone_code: (z.summary.expected_assets, z.summary.found, z.last_scan_at is not None)
            for z in overview.zones
            if z.zone_code in (here.code, other.code)
        }

    assert zones() == {here.code: (2, 0, False), other.code: (1, 0, False)}
    scanner(db, work)(chair)
    assert zones() == {here.code: (2, 1, True), other.code: (1, 0, False)}


def test_report(db: Session, user: AppUser) -> None:
    home = zone(db)
    current = period(db)
    work = InventorySession(period_id=current.id, zone_id=home.id, started_at=NOW)
    db.add(work)
    db.flush()
    scan = scanner(db, work)
    chairs, missing = asset(db, home, quantity=3), asset(db, home)
    scan(chairs, quantity=2)
    scan(None, result="UNKNOWN_CODE", code="X9")
    close(db, current, work)

    before = report_values(db, user, current, home.code)
    assert tuple(before) == SHEETS
    summary = {row[0]: row[1] for row in before["Összesítő"] if row}
    assert (summary["Nyilvántartott tétel"], summary["Részleges"], summary["Hiányzik"]) == (2, 1, 1)
    assert [row[0] for row in before["Hiányzik"][1:]] == [missing.asset_number]
    assert [row[6:9] for row in before["Részleges és többlet"][1:]] == [(3, 2, -1)]
    assert [row[:2] for row in before["Ismeretlen kód"][1:]] == [("X9", 1)]
    assert before["Típusok szerint"][1:] == [("Nincs típus", 2, 1, 1)]

    update_asset(chairs.id, AssetUpdate(quantity=2), user, db)
    assert report_values(db, user, current, home.code) == before
