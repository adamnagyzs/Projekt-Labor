"""Az eszközlista Excel-exportja: ugyanazokkal a szűrőkkel, mint a lista, lapozás nélkül."""

from datetime import date
from decimal import Decimal
from typing import NamedTuple, cast

from fastapi import APIRouter, Depends, Response
from leltariv_contracts.assets import STATUS_LABELS, AssetStatus
from leltariv_contracts.filters import AssetFilter
from leltariv_infrastructure.db.models import AppUser, Asset, InventoryZone
from leltariv_infrastructure.db.session import get_db_session
from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import select
from sqlalchemy.orm import Session

from leltariv_server.api.asset_filters import asset_filters, filter_conditions
from leltariv_server.api.assets import (
    current_rooms,
    primary_inventory_numbers,
    types_and_responsibles,
)
from leltariv_server.dependencies import require_current_user
from leltariv_server.services.xlsx import finish_sheet, header_row, xlsx_response

router = APIRouter(prefix="/api/v1", tags=["exports"])

COLUMNS = [
    "Körzet",
    "Eszközszám",
    "Alszám",
    "Leltárszám",
    "Megnevezés",
    "Típus",
    "Felelős",
    "Helyiség",
    "Állapot",
    "Darab",
    "Aktiválás",
    "Bruttó érték",
    "Gyári szám",
]
DATE_FORMAT = "yyyy.mm.dd"
VALUE_FORMAT = "#,##0"
DATE_COLUMN = COLUMNS.index("Aktiválás") + 1
VALUE_COLUMN = COLUMNS.index("Bruttó érték") + 1


class ExportRow(NamedTuple):
    """Az export egy sora, az oszlopok sorrendjében."""

    zone_code: str
    asset_number: str
    sub_number: int
    inventory_number: str | None
    name: str
    asset_type: str | None
    responsible: str | None
    room: str | None
    status: AssetStatus
    quantity: int
    activated_on: date | None
    gross_value: Decimal | None
    serial_number: str | None


def asset_workbook(rows: list[ExportRow]) -> Workbook:
    """Az „Eszközök” munkalap: rögzített, szűrhető fejléc, a számok és dátumok típusosan."""
    wb = Workbook()
    ws = cast(Worksheet, wb.active)
    ws.title = "Eszközök"
    header_row(ws, COLUMNS)

    for row in rows:
        ws.append(
            [
                row.zone_code,
                # az eszközszám és a leltárszám kód, nem mennyiség: szövegként marad,
                # különben a vezető nullák elvesznek (pl. 032268)
                row.asset_number,
                row.sub_number,
                row.inventory_number,
                row.name,
                row.asset_type,
                row.responsible,
                row.room,
                STATUS_LABELS.get(row.status, row.status),
                row.quantity,
                row.activated_on,
                row.gross_value,
                row.serial_number,
            ]
        )
        ws.cell(row=ws.max_row, column=DATE_COLUMN).number_format = DATE_FORMAT
        ws.cell(row=ws.max_row, column=VALUE_COLUMN).number_format = VALUE_FORMAT

    finish_sheet(ws)
    return wb


@router.get(
    "/assets/export.xlsx",
    response_class=Response,
    summary="Az eszközlista Excelben, a lista szűrőivel, lapozás nélkül",
)
def export_assets(
    filters: AssetFilter = Depends(asset_filters),  # noqa: B008
    _current_user: AppUser = Depends(require_current_user),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    conditions = filter_conditions(session, filters)
    found = session.execute(
        select(Asset, InventoryZone.code)
        .join(InventoryZone, Asset.zone_id == InventoryZone.id, isouter=True)
        .where(*conditions)
        .order_by(Asset.asset_number, Asset.sub_number)
    ).all()

    # A kiegészítő adatok a teljes id-listára egy-egy lekérdezéssel jönnek, nem soronként.
    asset_ids = [asset.id for asset, _ in found]
    inventory_numbers = primary_inventory_numbers(session, asset_ids)
    labels = types_and_responsibles(session, asset_ids)
    rooms = current_rooms(session, asset_ids)

    rows: list[ExportRow] = []
    for asset, zone_code in found:
        asset_type, responsible = labels.get(asset.id, (None, None))
        rows.append(
            ExportRow(
                zone_code=zone_code or "",
                asset_number=asset.asset_number,
                sub_number=asset.sub_number,
                inventory_number=inventory_numbers.get(asset.id),
                name=asset.name,
                asset_type=asset_type,
                responsible=responsible,
                room=rooms.get(asset.id),
                status=cast(AssetStatus, asset.status),
                quantity=asset.quantity,
                activated_on=asset.activated_on,
                gross_value=asset.gross_value,
                serial_number=asset.serial_number,
            )
        )

    return xlsx_response(asset_workbook(rows), "eszkozlista.xlsx")
