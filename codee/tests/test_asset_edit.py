from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException, Request
from leltariv_contracts.assets import AssetCreate, AssetUpdate
from leltariv_contracts.filters import AssetFilter
from leltariv_infrastructure.db.models import AppUser, AssetEdit, InventorySession
from leltariv_server.api.asset_edits import CODE_TAKEN, NUMBER_TAKEN, create_asset, update_asset
from leltariv_server.api.assets import list_assets
from leltariv_server.api.history import get_asset_history
from leltariv_server.main import database_error
from leltariv_server.services.comparison import build_comparison
from sqlalchemy import select
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from tests import test_db_rules
from tests.test_db_rules import NOW, asset, close, period, scanner, zone

TEST_DATABASE_URL = test_db_rules.TEST_DATABASE_URL
db = test_db_rules.db
user = test_db_rules.user

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL nincs beállítva")


def new_asset(zone_code: str, number: str, inventory: str | None = None) -> AssetCreate:
    return AssetCreate(
        asset_number=number,
        name="Kézi szék",
        zone_code=zone_code,
        inventory_number=inventory,
        serial_number="AB12345678",
        activated_on=date(2026, 3, 1),
        gross_value=Decimal("15000"),
    )


def conflict(db: Session, user: AppUser, request: AssetCreate) -> str:
    with pytest.raises(HTTPException) as error:
        create_asset(request, user, db)
    assert error.value.status_code == 409
    return str(error.value.detail)


def test_create_and_edit(db: Session, user: AppUser) -> None:
    home = zone(db)
    detail = create_asset(new_asset(home.code, "88880001", "1234567"), user, db)
    assert (detail.inventory_number, detail.quantity, detail.gross_value) == (
        "1234567",
        1,
        Decimal("15000.00"),
    )
    assert {(c.code, c.code_type) for c in detail.codes} == {
        ("1234567", "LELTARSZAM"),
        ("88880001", "ESZKOZSZAM"),
        ("AB12345678", "GYARI_SZAM"),
    }

    assert conflict(db, user, new_asset(home.code, "88880001")) == NUMBER_TAKEN
    assert conflict(db, user, new_asset(home.code, "88880002", "1234567")) == CODE_TAKEN

    update = AssetUpdate(name="Kézi szék, kék", quantity=3, gross_value=Decimal("15000.00"))
    changed = update_asset(detail.id, update, user, db)
    assert (changed.name, changed.quantity) == ("Kézi szék, kék", 3)
    update_asset(detail.id, update, user, db)
    edits = db.scalars(select(AssetEdit).where(AssetEdit.asset_id == detail.id)).all()
    assert sorted((e.field, e.old_value, e.new_value) for e in edits) == [
        ("name", "Kézi szék", "Kézi szék, kék"),
        ("quantity", "1", "3"),
    ]

    texts = {entry.text for entry in get_asset_history(detail.id, user, db)}
    assert {
        "Felvétel kézzel.",
        "Darabszám: 1 → 3",
        "Megnevezés: Kézi szék → Kézi szék, kék",
    } <= texts

    changed = update_asset(detail.id, AssetUpdate(serial_number="ZX98765432"), user, db)
    assert ("ZX98765432", "GYARI_SZAM") in {(c.code, c.code_type) for c in changed.codes}
    assert "AB12345678" not in {c.code for c in changed.codes}


def test_edit_after_close_keeps_closed_result(db: Session, user: AppUser) -> None:
    home = zone(db)
    current = period(db)
    work = InventorySession(period_id=current.id, zone_id=home.id, started_at=NOW)
    db.add(work)
    db.flush()
    chairs = asset(db, home, quantity=3)
    scanner(db, work)(chairs, quantity=3)
    close(db, current, work)
    before = build_comparison(db, current, home)

    update_asset(chairs.id, AssetUpdate(quantity=5), user, db)

    after = build_comparison(db, current, home)
    assert after.summary == before.summary
    assert [(r.asset.id, r.expected, r.category) for r in after.rows] == [(chairs.id, 3, "FOUND")]


def test_bad_input_is_not_a_server_error(db: Session, user: AppUser) -> None:
    home = zone(db)
    with pytest.raises(HTTPException) as error:
        create_asset(
            new_asset(home.code, "88880101").model_copy(update={"asset_type_id": 999999}), user, db
        )
    assert error.value.status_code == 404

    huge = new_asset(home.code, "88880102").model_copy(update={"gross_value": Decimal("1e30")})
    with pytest.raises(DataError) as data_error:
        create_asset(huge, user, db)
    db.rollback()
    assert (
        asyncio.run(database_error(Request({"type": "http"}), data_error.value)).status_code == 422
    )


def test_search_wildcards_are_literal(db: Session, user: AppUser) -> None:
    home = zone(db)
    percent, _ = asset(db, home), asset(db, home)
    percent.name, percent.name_normalized = "50% kedvezmény", "50% kedvezmeny"
    db.flush()
    for q in ("%", "_"):
        page = list_assets(
            filters=AssetFilter(zone=home.code, q=q, field="nev"),
            page=1,
            page_size=100,
            _current_user=user,
            session=db,
        )
        expected: set[str] = {percent.asset_number} if q == "%" else set()
        assert {item.asset_number for item in page.items} == expected
