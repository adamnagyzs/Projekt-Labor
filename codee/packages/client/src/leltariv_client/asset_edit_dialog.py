"""Új eszköz felvétele és egy eszköz adatainak módosítása (Sanyi tölti ki, 11–12. alkalom).

CSONK: az aláírás végleges, Ádám már bekötheti az eszközlista Új eszköz gombjára.
"""

from uuid import UUID

from PySide6.QtWidgets import QDialog, QWidget


class AssetEditDialog(QDialog):
    """`asset_id is None`: üres űrlap az új eszközhöz; különben az adatlap szerkesztése.

    Sikeres mentés után `accept()`, és a `result_detail` az új adatlap (`AssetDetail`).
    """

    def __init__(self, api, token: str, asset_id: UUID | None, parent: QWidget | None = None):
        super().__init__(parent)
        raise NotImplementedError("Az eszköz szerkesztő ablaka a 11–12. alkalomban készül.")
