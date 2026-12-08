from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from leltariv_contracts.filters import AssetFilter
from leltariv_infrastructure.db.models import (
    AppUser,
    AssetCode,
    AssetEdit,
    AssetResponsible,
    InventorySession,
    Person,
)
from leltariv_server.api.assets import list_assets
from leltariv_server.services.label_codes import label_code
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.test_db_rules import TEST_DATABASE_URL, asset, db, period, scanner, user, zone

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="TEST_DATABASE_URL nincs beállítva (csak a CI-ban fut)"
)

__all__ = ["db", "user"]


def numbers(db: Session, user: AppUser, f: AssetFilter) -> set[str]:
    page = list_assets(filters=f, page=1, page_size=100, _current_user=user, session=db)
    return {item.asset_number for item in page.items}


def test_asset_edit_is_append_only(db: Session, user: AppUser) -> None:
    item = asset(db, zone(db))
    edit = AssetEdit(
        asset_id=item.id, field="quantity", old_value="1", new_value="2", changed_by=user.id
    )
    db.add(edit)
    db.flush()

    for statement in ("UPDATE asset_edit SET new_value = '3'", "DELETE FROM asset_edit"):
        with pytest.raises(IntegrityError), db.begin_nested():
            db.execute(text(f"{statement} WHERE id = :id"), {"id": edit.id})

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(AssetEdit(asset_id=item.id, field="status", old_value="A", new_value="B"))
        db.flush()


def test_users_are_kept_and_emails_unique(db: Session, user: AppUser) -> None:
    user.email = "Teszt.Admin@leltariv.local"
    db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(AppUser(display_name="Másik", role="OLVASO", email="teszt.admin@LELTARIV.local"))
        db.flush()
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text("DELETE FROM app_user WHERE id = :id"), {"id": user.id})


def test_label_code(db: Session) -> None:
    home = zone(db)
    numbered, bare, other = asset(db, home), asset(db, home), asset(db, home)
    db.add(
        AssetCode(
            asset_id=numbered.id,
            zone_id=home.id,
            code="024540",
            code_normalized="024540",
            code_type="LELTARSZAM",
            is_primary=True,
        )
    )
    db.flush()

    assert label_code(db, numbered) == "024540"
    first = label_code(db, bare)
    assert first == f"9{home.code}000001"
    assert label_code(db, bare) == first
    assert label_code(db, other) == f"9{home.code}000002"


def test_new_filters(db: Session, user: AppUser) -> None:
    home = zone(db)
    cheap = asset(db, home, gross_value=Decimal("1000"), activated_on=date(2019, 5, 1))
    dear = asset(db, home, gross_value=Decimal("2500000"), activated_on=date(2024, 3, 1))
    owner = Person(name="Teszt Felelős")
    db.add(owner)
    db.flush()
    db.add(AssetResponsible(asset_id=dear.id, person_id=owner.id))
    db.flush()

    base = AssetFilter(zone=home.code)
    assert numbers(db, user, base) == {cheap.asset_number, dear.asset_number}
    assert numbers(db, user, base.model_copy(update={"value_min": Decimal("1000000")})) == {
        dear.asset_number
    }
    assert numbers(db, user, base.model_copy(update={"activated_to": date(2020, 1, 1)})) == {
        cheap.asset_number
    }
    assert numbers(db, user, base.model_copy(update={"no_responsible": True})) == {
        cheap.asset_number
    }


def test_period_result_filter(db: Session, user: AppUser) -> None:
    home = zone(db)
    found, missing = asset(db, home), asset(db, home)
    current = period(db)
    work = InventorySession(period_id=current.id, zone_id=home.id)
    db.add(work)
    db.flush()
    scanner(db, work)(found)

    f = AssetFilter(zone=home.code, period_id=current.id, period_result="MISSING")
    assert numbers(db, user, f) == {missing.asset_number}
    assert numbers(db, user, f.model_copy(update={"period_result": "FOUND"})) == {
        found.asset_number
    }

    with pytest.raises(HTTPException) as error:
        numbers(db, user, f.model_copy(update={"period_id": None}))
    assert error.value.status_code == 422


def test_asset_number_search_without_own_code(db: Session, user: AppUser) -> None:
    home = zone(db)
    item = asset(db, home)
    db.add(
        AssetCode(
            asset_id=item.id,
            zone_id=home.id,
            code=item.asset_number,
            code_normalized=item.asset_number,
            code_type="LELTARSZAM",
            is_primary=True,
        )
    )
    db.flush()

    for field in ("ESZKOZSZAM", "LELTARSZAM", "mind"):
        found = AssetFilter(zone=home.code, q=item.asset_number, field=field)
        assert numbers(db, user, found) == {item.asset_number}
    by_serial = AssetFilter(zone=home.code, q=item.asset_number, field="GYARI_SZAM")
    assert numbers(db, user, by_serial) == set()
