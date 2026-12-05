"""Az eszközlista szűrői egy helyen: a lista és az Excel-export ugyanezzel szűr.

Az `asset_filters` FastAPI-függőség a query paraméterekből `AssetFilter`-t épít, a
`filter_conditions` pedig ebből SQL-feltételeket. Ha egy szűrő ide kerül, a listán és az
exportban is megjelenik, és a kettő nem mondhat mást.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, Query
from fastapi import status as http_status
from leltariv_contracts.assets import AssetStatus, SearchField
from leltariv_contracts.filters import AssetFilter
from leltariv_contracts.inventory import ComparisonCategory
from leltariv_domain.normalization import normalize_code, normalize_text
from leltariv_infrastructure.db.models import (
    Asset,
    AssetCode,
    AssetResponsible,
    InventoryPeriod,
    InventorySession,
    InventoryZone,
    Scan,
)
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement


def room_scans() -> Select[tuple[Scan]]:
    """Az aktív időszak helyiséggel rögzített, vissza nem vont beolvasásai.

    Az eszköz helye nem az eszköz mezője, hanem a naplóból számolt érték: ahol utoljára
    beolvasták. A visszavonó sor és az, amit visszavontak, nem számít helymegállapításnak.
    """
    undone = select(Scan.compensates_scan_id).where(Scan.compensates_scan_id.is_not(None))
    return (
        select(Scan)
        .join(InventorySession, Scan.session_id == InventorySession.id)
        .join(InventoryPeriod, InventorySession.period_id == InventoryPeriod.id)
        .where(
            Scan.room_id.is_not(None),
            Scan.compensates_scan_id.is_(None),
            Scan.id.not_in(undone),
            InventoryPeriod.state == "ACTIVE",
        )
    )


def asset_filters(
    zone: str | None = Query(
        default=None,
        description="A körzet kódja, például: 261. Üresen hagyva mindegyik körzet.",
    ),
    q: str | None = Query(default=None, description="Szabad szöveges keresőkifejezés."),
    field: SearchField = "mind",
    asset_type_id: int | None = Query(default=None, description="Eszköztípus azonosítója."),
    room_id: UUID | None = Query(  # noqa: B008
        default=None,
        description="Az aktív időszakban ebben a helyiségben beolvasott eszközök.",
    ),
    person_id: UUID | None = Query(  # noqa: B008
        default=None,
        description="Azok az eszközök, amelyeknek ez a személy a jelenlegi felelőse.",
    ),
    status: AssetStatus | None = None,
    main_only: bool = Query(default=False, description="Csak főeszközök, vagyis alszám 0."),
    multi_only: bool = Query(default=False, description="Csak több darabos tételek."),
    value_min: Decimal | None = Query(default=None, ge=0, description="Bruttó érték, Ft-tól."),  # noqa: B008
    value_max: Decimal | None = Query(default=None, ge=0, description="Bruttó érték, Ft-ig."),  # noqa: B008
    activated_from: date | None = Query(default=None, description="Aktiválás napjától."),  # noqa: B008
    activated_to: date | None = Query(default=None, description="Aktiválás napjáig."),  # noqa: B008
    no_responsible: bool = Query(default=False, description="Csak a felelős nélküliek."),
    period_id: UUID | None = Query(  # noqa: B008
        default=None, description="Leltári időszak az eredmény szerinti szűréshez."
    ),
    period_result: ComparisonCategory | None = Query(  # noqa: B008
        default=None,
        description="Leltári eredmény az időszakban; időszak és körzet kell hozzá.",
    ),
) -> AssetFilter:
    return AssetFilter(
        zone=zone,
        q=q,
        field=field,
        asset_type_id=asset_type_id,
        room_id=room_id,
        person_id=person_id,
        status=status,
        main_only=main_only,
        multi_only=multi_only,
        value_min=value_min,
        value_max=value_max,
        activated_from=activated_from,
        activated_to=activated_to,
        no_responsible=no_responsible,
        period_id=period_id,
        period_result=period_result,
    )


def filter_conditions(session: Session, f: AssetFilter) -> list[ColumnElement[bool]]:
    """Az `AssetFilter`-ből SQL-feltételek.

    Ismeretlen körzetnél 404, időszak vagy körzet nélküli eredményszűrőnél 422.
    """
    conditions: list[ColumnElement[bool]] = []
    zone: InventoryZone | None = None

    if f.zone is not None:
        zone = session.scalar(select(InventoryZone).where(InventoryZone.code == f.zone))
        if zone is None:
            raise HTTPException(
                status_code=http_status.HTTP_404_NOT_FOUND,
                detail="A megadott körzet nem található.",
            )
        conditions.append(Asset.zone_id == zone.id)

    if f.asset_type_id is not None:
        conditions.append(Asset.asset_type_id == f.asset_type_id)
    if f.status is not None:
        conditions.append(Asset.status == f.status)
    if f.room_id is not None:
        in_room = room_scans().where(Scan.room_id == f.room_id).with_only_columns(Scan.asset_id)
        conditions.append(Asset.id.in_(in_room))

    current_responsibles = select(AssetResponsible.asset_id).where(
        AssetResponsible.valid_to.is_(None)
    )
    if f.person_id is not None:
        conditions.append(
            Asset.id.in_(current_responsibles.where(AssetResponsible.person_id == f.person_id))
        )
    if f.no_responsible:
        conditions.append(Asset.id.not_in(current_responsibles))

    if f.main_only:
        conditions.append(Asset.sub_number == 0)
    if f.multi_only:
        conditions.append(Asset.quantity > 1)
    if f.value_min is not None:
        conditions.append(Asset.gross_value >= f.value_min)
    if f.value_max is not None:
        conditions.append(Asset.gross_value <= f.value_max)
    if f.activated_from is not None:
        conditions.append(Asset.activated_on >= f.activated_from)
    if f.activated_to is not None:
        conditions.append(Asset.activated_on <= f.activated_to)

    if f.q:
        code_filters: list[ColumnElement[bool]] = [
            AssetCode.code_normalized.contains(normalize_code(f.q))
        ]
        if zone is not None:
            code_filters.append(AssetCode.zone_id == zone.id)
        if f.field not in ("mind", "nev"):
            code_filters.append(AssetCode.code_type == f.field)

        by_name = Asset.name_normalized.contains(normalize_text(f.q))
        by_code = Asset.id.in_(select(AssetCode.asset_id).where(*code_filters))
        conditions.append({"mind": or_(by_name, by_code), "nev": by_name}.get(f.field, by_code))

    if f.period_result is not None:
        conditions.append(Asset.id.in_(result_asset_ids(session, f, zone)))

    return conditions


def result_asset_ids(session: Session, f: AssetFilter, zone: InventoryZone | None) -> list[UUID]:
    """Az időszak adott eredményű eszközei, ugyanabból a számításból, mint az összehasonlítás."""
    period = session.get(InventoryPeriod, f.period_id) if f.period_id is not None else None
    if period is None or zone is None:
        raise HTTPException(
            status_code=422,  # a Starlette neve verziónként változik
            detail="Az eredmény szerinti szűréshez időszak és körzet kell.",
        )
    # Helyben importálva: a comparison az eszközlista segédeit használja, az eszközlista pedig
    # ezt a modult, így a modul szintjén körbeérne az import.
    from leltariv_server.services.comparison import build_comparison

    rows = build_comparison(session, period, zone).rows
    return [row.asset.id for row in rows if row.category == f.period_result]
