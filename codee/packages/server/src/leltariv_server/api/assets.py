from typing import cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi import status as http_status
from leltariv_contracts.assets import (
    AssetCodeOut,
    AssetDetail,
    AssetListItem,
    AssetPage,
    AssetStatus,
    CodeType,
    PersonOut,
)
from leltariv_contracts.filters import AssetFilter
from leltariv_infrastructure.db.models import (
    Asset,
    AssetCode,
    AssetResponsible,
    AssetType,
    InventoryZone,
    Person,
    Room,
    Scan,
)
from leltariv_infrastructure.db.session import get_db_session
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from leltariv_server.api.asset_filters import asset_filters, filter_conditions, room_scans
from leltariv_server.api.rooms import room_label
from leltariv_server.dependencies import require_current_user

router = APIRouter(prefix="/api/v1", tags=["assets"])


def primary_inventory_numbers(
    session: Session,
    asset_ids: list[UUID],
) -> dict[UUID, str]:
    """Eszközönként visszaadja az elsődleges leltárszámot egy lekérdezéssel."""
    if not asset_ids:
        return {}

    code_rows = session.execute(
        select(AssetCode.asset_id, AssetCode.code).where(
            AssetCode.asset_id.in_(asset_ids),
            AssetCode.code_type == "LELTARSZAM",
            AssetCode.is_primary.is_(True),
        )
    ).all()

    primary_codes: dict[UUID, str] = {}
    for asset_id, code in code_rows:
        primary_codes.setdefault(asset_id, code)

    return primary_codes


def types_and_responsibles(
    session: Session,
    asset_ids: list[UUID],
) -> dict[UUID, tuple[str | None, str | None]]:
    """Eszközönként a típus neve és a jelenlegi felelős neve, egy lekérdezéssel."""
    if not asset_ids:
        return {}

    rows = session.execute(
        select(Asset.id, AssetType.name, Person.name)
        .join(AssetType, Asset.asset_type_id == AssetType.id, isouter=True)
        .join(
            AssetResponsible,
            (AssetResponsible.asset_id == Asset.id) & AssetResponsible.valid_to.is_(None),
            isouter=True,
        )
        .join(Person, AssetResponsible.person_id == Person.id, isouter=True)
        .where(Asset.id.in_(asset_ids))
    ).all()
    return {asset_id: (type_name, person_name) for asset_id, type_name, person_name in rows}


def asset_list_item(
    asset: Asset,
    zone_code: str | None,
    primary_codes: dict[UUID, str],
    labels: dict[UUID, tuple[str | None, str | None]] | None = None,
) -> AssetListItem:
    """Adatbázis-eszközből a közös lista-szerződésnek megfelelő objektumot épít.

    A `labels` a `types_and_responsibles` eredménye; ahol nincs megadva (például a
    beolvasás válaszában), ott a típus és a felelős üresen marad.
    """
    asset_type, responsible = (labels or {}).get(asset.id, (None, None))
    return AssetListItem(
        id=asset.id,
        asset_number=asset.asset_number,
        sub_number=asset.sub_number,
        name=asset.name,
        zone_code=zone_code or "",
        inventory_number=primary_codes.get(asset.id),
        quantity=asset.quantity,
        activated_on=asset.activated_on,
        serial_number=asset.serial_number,
        asset_type=asset_type,
        responsible=responsible,
        status=cast(AssetStatus, asset.status),
        gross_value=asset.gross_value,
    )


def current_rooms(session: Session, asset_ids: list[UUID]) -> dict[UUID, str]:
    """Eszközönként a számított hely, egy lekérdezéssel.

    A hely az, ahol az aktív időszakban utoljára beolvasták (ld. `room_scans`).
    """
    if not asset_ids:
        return {}
    last = (
        room_scans()
        .where(Scan.asset_id.in_(asset_ids))
        .with_only_columns(Scan.asset_id, Scan.room_id)
        .distinct(Scan.asset_id)
        .order_by(Scan.asset_id, Scan.scanned_at.desc())
        .subquery()
    )
    rows = session.execute(select(last.c.asset_id, Room).join(Room, Room.id == last.c.room_id))
    return {asset_id: room_label(room) for asset_id, room in rows.tuples()}


@router.get(
    "/assets",
    response_model=AssetPage,
    summary="Eszközök keresése és lapozott lekérdezése",
)
def list_assets(
    filters: AssetFilter = Depends(asset_filters),  # noqa: B008
    page: int = Query(default=1, ge=1, description="Oldalszám, 1-től kezdve."),
    page_size: int = Query(
        default=50,
        ge=1,
        le=100,
        description="Oldalméret, legfeljebb 100.",
    ),
    _current_user: object = Depends(require_current_user),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> AssetPage:
    """Kereshető, kombinálható szűrőkkel lapozott eszközlista.

    A `zone` elhagyható: ilyenkor minden körzet eszközei jönnek. A kliens
    körzetválasztójában ez a „Mind" állás, és az az alapértelmezett, tehát ha ez
    kötelező paraméter lenne, a felület már induláskor hibát kapna.
    """
    filters_sql = filter_conditions(session, filters)

    base_query = select(Asset).where(*filters_sql)
    total = session.scalar(select(func.count()).select_from(base_query.subquery())) or 0

    # A körzetkód eszközönként jön, nem a szűrőből: ha a `zone` üres, egy lapon
    # több körzet eszközei is szerepelhetnek.
    rows = session.execute(
        select(Asset, InventoryZone.code)
        .join(InventoryZone, Asset.zone_id == InventoryZone.id, isouter=True)
        .where(*filters_sql)
        .order_by(Asset.asset_number, Asset.sub_number)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    # Az elsődleges leltárszámokat egyetlen lekérdezéssel szedjük össze a laphoz.
    # Eszközönként külön lekérdezve egy 50-es lap 51 kört jelentene az adatbázishoz.
    asset_ids = [asset.id for asset, _ in rows]
    primary_codes = primary_inventory_numbers(session, asset_ids)
    labels = types_and_responsibles(session, asset_ids)

    items = [
        asset_list_item(asset, asset_zone_code, primary_codes, labels)
        for asset, asset_zone_code in rows
    ]

    return AssetPage(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


def asset_detail(session: Session, asset_id: UUID) -> AssetDetail:
    """Az eszköz adatlapját állítja össze a GET és PUT végpontok számára."""
    row = session.execute(
        select(Asset, InventoryZone.code, AssetType.name)
        .join(InventoryZone, Asset.zone_id == InventoryZone.id)
        .join(AssetType, Asset.asset_type_id == AssetType.id, isouter=True)
        .where(Asset.id == asset_id)
    ).one_or_none()

    if row is None:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail="A megadott eszköz nem található.",
        )

    asset, zone_code, asset_type_name = row

    code_rows = (
        session.execute(
            select(AssetCode)
            .where(AssetCode.asset_id == asset.id)
            .order_by(
                AssetCode.is_primary.desc(),
                AssetCode.code_type,
                AssetCode.code,
            )
        )
        .scalars()
        .all()
    )

    codes = [
        AssetCodeOut(
            code=code.code,
            code_type=cast(CodeType, code.code_type),
            is_primary=code.is_primary,
        )
        for code in code_rows
    ]

    accessory_rows = session.execute(
        select(Asset, InventoryZone.code)
        .join(InventoryZone, Asset.zone_id == InventoryZone.id)
        .where(Asset.parent_asset_id == asset.id)
        .order_by(Asset.sub_number)
    ).all()

    accessory_ids = [accessory.id for accessory, _ in accessory_rows]
    accessory_primary_codes = primary_inventory_numbers(session, accessory_ids)
    accessory_labels = types_and_responsibles(session, accessory_ids)

    accessories = [
        asset_list_item(
            accessory,
            accessory_zone_code,
            accessory_primary_codes,
            accessory_labels,
        )
        for accessory, accessory_zone_code in accessory_rows
    ]

    last_room_scan = session.scalars(
        room_scans().where(Scan.asset_id == asset.id).order_by(Scan.scanned_at.desc()).limit(1)
    ).first()
    room = session.get(Room, last_room_scan.room_id) if last_room_scan is not None else None

    person = session.scalar(
        select(Person)
        .join(AssetResponsible, AssetResponsible.person_id == Person.id)
        .where(AssetResponsible.asset_id == asset.id, AssetResponsible.valid_to.is_(None))
    )

    return AssetDetail(
        id=asset.id,
        asset_number=asset.asset_number,
        sub_number=asset.sub_number,
        name=asset.name,
        zone_code=zone_code,
        quantity=asset.quantity,
        activated_on=asset.activated_on,
        serial_number=asset.serial_number,
        asset_type=asset_type_name,
        asset_type_id=asset.asset_type_id,
        room=room_label(room) if room is not None else None,
        responsible=(
            PersonOut(id=person.id, name=person.name, org_unit=person.org_unit)
            if person is not None
            else None
        ),
        codes=codes,
        accessories=accessories,
        status=cast(AssetStatus, asset.status),
        inventory_number=next(
            (c.code for c in code_rows if c.code_type == "LELTARSZAM" and c.is_primary), None
        ),
        gross_value=asset.gross_value,
    )


@router.get(
    "/assets/{asset_id}",
    response_model=AssetDetail,
    summary="Egy eszköz részletes adatlapja",
)
def get_asset(
    asset_id: UUID,
    _current_user: object = Depends(require_current_user),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> AssetDetail:
    """A bejelentkezett felhasználónak visszaadja az eszköz adatlapját."""
    return asset_detail(session, asset_id)
