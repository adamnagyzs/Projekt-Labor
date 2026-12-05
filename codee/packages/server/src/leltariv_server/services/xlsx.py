"""Excel-munkafüzet válaszként: a leltári riport és az eszközlista exportja ugyanígy készül."""

from io import BytesIO
from urllib.parse import quote

from fastapi import Response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADER_FILL = PatternFill(fill_type="solid", start_color="D9E2F3", end_color="D9E2F3")


def header_row(ws: Worksheet, titles: list[str], widths: list[int] | None = None) -> None:
    """Félkövér, rögzített és szűrhető fejlécsor a munkalap első sorába.

    A szűrő az `ws.auto_filter.ref`, amit a sorok felírása után a `finish_sheet` állít be,
    mert akkor már tudjuk, meddig tart a táblázat.
    """
    ws.append(titles)
    for column, _title in enumerate(titles, start=1):
        cell = ws.cell(row=1, column=column)
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
        width = widths[column - 1] if widths else max(12, len(_title) + 2)
        ws.column_dimensions[get_column_letter(column)].width = width
    ws.freeze_panes = "A2"


def finish_sheet(ws: Worksheet) -> None:
    """A teljes táblázatra szűrő a fejlécen (a sorok felírása után hívandó)."""
    ws.auto_filter.ref = ws.dimensions


def xlsx_response(wb: Workbook, file_name: str) -> Response:
    """A munkafüzet letölthető válaszként, a megadott fájlnévvel."""
    buffer = BytesIO()
    wb.save(buffer)
    return Response(
        content=buffer.getvalue(),
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name)}",
        },
    )
