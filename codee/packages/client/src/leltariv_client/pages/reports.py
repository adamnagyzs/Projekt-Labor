"""A Riportok oldal: körzetenkénti eredmény, leltári riport, eszközlista (Dani, 11–12. alkalom).

CSONK: az aláírás végleges, Ádám már beteheti a menübe. Amíg nincs kész, egy mondatot mutat.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class ReportsPage(QWidget):
    def __init__(self, api, token: str, role: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.api = api
        self.token = token
        self.role = role
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "A Riportok oldal a 11–12. alkalomban készül.",
                alignment=Qt.AlignmentFlag.AlignCenter,
            )
        )
