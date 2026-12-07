"""A címkelap PDF-je: (kód, megnevezés) párokból öntapadós ívre nyomtatható vonalkódok.

Adatbázis nélküli függvény, hogy önmagában tesztelhető legyen; a kód kiadása
(`label_code`) és a végpont a `leltariv_server.api.labels`-ben van.
"""

# A reportlab nem tipizált (a typeshed-csonkjai is félkészek): a rajzoló hívásai Unknown
# típusúak, ezért ebben az egy fájlban az ezekre vonatkozó ellenőrzéseket kikapcsoljuk.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownVariableType=false

from __future__ import annotations

import io

from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

#: A szokásos öntapadós ív: 3 oszlop × 8 sor, egy címke 70 × 37 mm, margó nélkül.
COLUMNS = 3
ROWS = 8
LABELS_PER_PAGE = COLUMNS * ROWS
LABEL_WIDTH = 70 * mm
LABEL_HEIGHT = 37 * mm

BARCODE_HEIGHT = 14 * mm
BARCODE_MAX_WIDTH = 62 * mm
#: A vonalkód teteje ennyivel van a címke felső széle alatt.
TOP_PADDING = 6.5 * mm
CODE_FONT_SIZE = 9
NAME_FONT_SIZE = 7
NAME_MAX_LENGTH = 32

# A beépített Helvetica csak Latin-1 betűket ismer, az „ő” és „ű” nincs benne: a hozzá
# legközelebbi Latin-1 betűre cseréljük, hogy ne kelljen betűtípusfájlt csomagolni.
HU_FALLBACK = str.maketrans("őűŐŰ", "õûÕÛ")


def _shorten(name: str) -> str:
    """A megnevezés legfeljebb 32 karakter; a hosszabbat levágjuk, a végére „…” kerül."""
    if len(name) <= NAME_MAX_LENGTH:
        return name
    return name[: NAME_MAX_LENGTH - 1].rstrip() + "…"


def _draw_label(pdf: canvas.Canvas, left: float, top: float, code: str, name: str) -> None:
    """Egy címke a (left, top) bal felső saroktól: vonalkód, alatta a kód és a megnevezés."""
    center = left + LABEL_WIDTH / 2

    # A modulok száma a kódtól függ: előbb 1 pontos vonallal mérünk, aztán úgy skálázunk,
    # hogy a vonalkód pontosan kitöltse a 62 mm-t. A csendes zónát a címke széle adja.
    modules = float(Code128(code, barWidth=1, quiet=0).width)
    barcode = Code128(code, barHeight=BARCODE_HEIGHT, barWidth=BARCODE_MAX_WIDTH / modules, quiet=0)
    barcode_bottom = top - TOP_PADDING - BARCODE_HEIGHT
    barcode.drawOn(pdf, center - float(barcode.width) / 2, barcode_bottom)

    pdf.setFont("Helvetica", CODE_FONT_SIZE)
    pdf.drawCentredString(center, barcode_bottom - 4 * mm, code.translate(HU_FALLBACK))
    pdf.setFont("Helvetica", NAME_FONT_SIZE)
    pdf.drawCentredString(center, barcode_bottom - 8 * mm, _shorten(name).translate(HU_FALLBACK))


def label_sheet_pdf(labels: list[tuple[str, str]]) -> bytes:
    """(kód, megnevezés) párokból A4-es, 3 × 8 címkés PDF; 24 címkénként új lap."""
    buffer = io.BytesIO()
    page_width, page_height = A4
    pdf = canvas.Canvas(buffer, pagesize=(page_width, page_height))
    pdf.setTitle("Címkék")

    for index, (code, name) in enumerate(labels):
        if index and index % LABELS_PER_PAGE == 0:
            pdf.showPage()
        position = index % LABELS_PER_PAGE
        row, column = divmod(position, COLUMNS)  # balról jobbra, fentről lefelé
        _draw_label(
            pdf,
            left=column * LABEL_WIDTH,
            top=page_height - row * LABEL_HEIGHT,
            code=code,
            name=name,
        )

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
