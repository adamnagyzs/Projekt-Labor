from collections import defaultdict
from datetime import datetime

from leltariv_contracts.assets import AssetListItem
from leltariv_contracts.inventory import ComparisonOut, ComparisonRow
from leltariv_domain.normalization import normalize_code
from leltariv_infrastructure.db.models import (
    AppUser,
    InventoryPeriod,
    InventorySession,
    InventoryZone,
    Scan,
)
from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import select
from sqlalchemy.orm import Session

from leltariv_server.services.xlsx import finish_sheet, header_row

SHEETS = (
    "Összesítő",
    "Hiányzik",
    "Részleges és többlet",
    "Megtalált",
    "Más körzetből",
    "Ismeretlen kód",
    "Típusok szerint",
)
ASSET_COLUMNS = ["Eszközszám", "Alszám", "Leltárszám", "Megnevezés", "Típus", "Felelős"]
VERIFICATION_LABELS = {"DIRECT": "közvetlen", "INHERITED": "a főeszköz alapján"}
DATE_FORMAT = "yyyy-mm-dd hh:mm"

Cell = str | int | float | datetime | None


def local(at: datetime | None) -> datetime | None:
    return at.astimezone().replace(tzinfo=None) if at is not None else None


def asset_cells(asset: AssetListItem) -> list[Cell]:
    return [
        asset.asset_number,
        asset.sub_number,
        asset.inventory_number,
        asset.name,
        asset.asset_type,
        asset.responsible,
    ]


def write_rows(ws: Worksheet, rows: list[list[Cell]]) -> None:
    for values in rows:
        ws.append(values)
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, datetime):
                cell.number_format = DATE_FORMAT


def table(wb: Workbook, title: str, columns: list[str], rows: list[list[Cell]]) -> None:
    ws = wb.create_sheet(title)
    header_row(ws, columns)
    write_rows(ws, rows)
    finish_sheet(ws)


def by_type(rows: list[ComparisonRow]) -> list[list[Cell]]:
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        if row.expected == 0:
            continue
        item = counts[row.asset.asset_type or "Nincs típus"]
        item[0] += 1
        item[1 if row.category != "MISSING" else 2] += 1
    return [[name, *values] for name, values in sorted(counts.items())]


def report_workbook(
    comparison: ComparisonOut, unknown_details: dict[str, tuple[datetime, str | None]]
) -> Workbook:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = SHEETS[0]
    s = comparison.summary
    header_row(ws, ["Adat", "Érték"], [34, 40])
    write_rows(
        ws,
        [
            ["Időszak", comparison.period.name],
            ["Körzet", comparison.zone_code],
            ["Lezárás ideje", local(comparison.period.closed_at) or "nincs lezárva"],
            ["Nyilvántartott tétel", s.expected_assets],
            ["Megtalált", s.found],
            ["ebből a főeszköz alapján", s.inherited],
            ["Részleges", s.partial],
            ["Hiányzik", s.missing],
            ["Többlet", s.surplus],
            ["Más körzetből", s.foreign],
            ["Ismeretlen kód", s.unknown],
            ["Készültség (%)", s.progress_percent],
            [],
            ["Leltározó aláírása", "____________________"],
            ["Dátum", "____________________"],
        ],
    )

    rows = comparison.rows
    table(
        wb,
        SHEETS[1],
        [*ASSET_COLUMNS, "Elvárt db", "Előkerült (körzet)"],
        [
            [*asset_cells(r.asset), r.expected, r.found_in_zone]
            for r in rows
            if r.category == "MISSING"
        ],
    )
    table(
        wb,
        SHEETS[2],
        [*ASSET_COLUMNS, "Elvárt db", "Talált db", "Eltérés", "Helyiség"],
        [
            [*asset_cells(r.asset), r.expected, r.counted, r.difference, r.room]
            for r in rows
            if r.category in ("PARTIAL", "SURPLUS")
        ],
    )
    table(
        wb,
        SHEETS[3],
        [*ASSET_COLUMNS, "Talált db", "Minősítés", "Helyiség"],
        [
            [
                *asset_cells(r.asset),
                r.counted,
                VERIFICATION_LABELS.get(r.verification or "DIRECT"),
                r.room,
            ]
            for r in rows
            if r.category == "FOUND"
        ],
    )
    table(
        wb,
        SHEETS[4],
        [*ASSET_COLUMNS, "Saját körzet", "Darab", "Helyiség"],
        [[*asset_cells(f.asset), f.home_zone_code, f.quantity, f.room] for f in comparison.foreign],
    )
    unknown_rows: list[list[Cell]] = []
    for u in comparison.unknown:
        at, by = unknown_details.get(normalize_code(u.raw_code), (None, None))
        unknown_rows.append([u.raw_code, u.quantity, u.room, local(at), by])
    table(
        wb, SHEETS[5], ["Kód", "Darab", "Helyiség", "Utolsó beolvasás", "Leltározó"], unknown_rows
    )
    table(wb, SHEETS[6], ["Típus", "Nyilvántartott", "Megtalált", "Hiányzó"], by_type(rows))
    return wb


def unknown_scan_details(
    session: Session, period: InventoryPeriod, zone: InventoryZone
) -> dict[str, tuple[datetime, str | None]]:
    undone = select(Scan.compensates_scan_id).where(Scan.compensates_scan_id.is_not(None))
    details: dict[str, tuple[datetime, str | None]] = {}
    for code, at, name in session.execute(
        select(Scan.code_normalized, Scan.scanned_at, AppUser.display_name)
        .join(InventorySession, Scan.session_id == InventorySession.id)
        .join(AppUser, Scan.scanned_by == AppUser.id, isouter=True)
        .where(
            InventorySession.period_id == period.id,
            InventorySession.zone_id == zone.id,
            Scan.asset_id.is_(None),
            Scan.compensates_scan_id.is_(None),
            Scan.id.not_in(undone),
        )
        .order_by(Scan.scanned_at)
    ):
        details[code] = (at, name)
    return details
