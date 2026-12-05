from datetime import date, datetime
from decimal import Decimal
from typing import cast

from leltariv_server.api.exports import COLUMNS, ExportRow, asset_workbook
from openpyxl.worksheet.worksheet import Worksheet


def row(asset_number: str, activated_on: date | None) -> ExportRow:
    return ExportRow(
        zone_code="262",
        asset_number=asset_number,
        sub_number=0,
        inventory_number="032268",
        name="Hőlégfúvó",
        asset_type="Mérőműszer",
        responsible="Kiss Anna",
        room="B épület 101",
        status="ACTIVE",
        quantity=2,
        activated_on=activated_on,
        gross_value=Decimal("125000"),
        serial_number=None,
    )


def sheet(rows: list[ExportRow]) -> Worksheet:
    return cast(Worksheet, asset_workbook(rows).active)


def test_header_is_the_13_columns() -> None:
    ws = sheet([])
    assert ws.title == "Eszközök"
    assert [cell.value for cell in ws[1]] == COLUMNS
    assert len(COLUMNS) == 13


def test_two_rows_after_the_header() -> None:
    ws = sheet([row("1000054", date(2021, 9, 1)), row("1004075", None)])
    assert ws.max_row == 3
    assert ws.cell(row=2, column=9).value == "Aktív"
    assert ws.cell(row=2, column=10).value == 2


def test_activation_is_a_date_cell() -> None:
    ws = sheet([row("1000054", date(2021, 9, 1))])
    activated = ws.cell(row=2, column=COLUMNS.index("Aktiválás") + 1)
    assert isinstance(activated.value, datetime | date)
    assert activated.number_format == "yyyy.mm.dd"


def test_header_is_frozen() -> None:
    assert sheet([row("1000054", None)]).freeze_panes == "A2"
