from uuid import UUID

from PySide6.QtWidgets import QDialog, QWidget


class AssetEditDialog(QDialog):
    def __init__(self, api, token: str, asset_id: UUID | None, parent: QWidget | None = None):
        super().__init__(parent)
        raise NotImplementedError("Az eszköz szerkesztő ablaka a 11–12. alkalomban készül.")
