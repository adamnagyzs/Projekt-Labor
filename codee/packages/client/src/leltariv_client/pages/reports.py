"""Riportok: egy leltári időszak eredménye körzetenként, és a letölthető riportok."""

from datetime import date
from uuid import UUID

from leltariv_contracts.filters import AssetFilter
from leltariv_contracts.inventory import PeriodOut, PeriodOverview
from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from leltariv_client.downloads import save_asset_export, save_download
from leltariv_client.worker import Worker

COLUMNS = [
    "Körzet",
    "Nyilvántartott",
    "Megtalált",
    "Hiányzik",
    "Részleges",
    "Többlet",
    "Készültség",
]
NO_PERIOD = "Még nincs leltári időszak. Az Adminisztráció oldalon nyitható."


def _number_item(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


def _percent(value: float) -> str:
    """Egy tizedesre, magyar tizedesvesszővel: 87,5%."""
    return f"{value:.1f}".replace(".", ",") + "%"


def _report_year(period: PeriodOut) -> int:
    if period.year is not None:
        return period.year
    return period.opened_at.year if period.opened_at is not None else date.today().year


class ReportsPage(QWidget):
    def __init__(self, api, token: str, role: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.api = api
        self.token = token
        # a riportot és az exportot mindenki letöltheti: szerepkör szerint itt nincs rejtett gomb
        self.role = role
        self._latest_load: object | None = None

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Időszak:"))
        self.period_combo = QComboBox()
        top.addWidget(self.period_combo, 1)
        self.refresh_button = QPushButton("Frissítés")
        top.addWidget(self.refresh_button)
        layout.addLayout(top)

        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: red;")
        self.error_label.hide()
        layout.addWidget(self.error_label)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        self.empty_label = QLabel(NO_PERIOD)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)

        # az üres állapot mondata a táblázat helyén jelenik meg
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty_label)
        layout.addWidget(self.stack, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.export_button = QPushButton("A körzet eszközlistája Excelben…")
        self.report_button = QPushButton("Leltári riport letöltése…")
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.report_button)
        layout.addLayout(buttons)

        self.period_combo.currentIndexChanged.connect(self.load_overview)
        self.refresh_button.clicked.connect(self.load_periods)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.report_button.clicked.connect(self.download_report)
        self.export_button.clicked.connect(self.export_zone)

        self._update_buttons()
        self.load_periods()

    # --- kiválasztás ---------------------------------------------------------------------

    def selected_period(self) -> PeriodOut | None:
        period = self.period_combo.currentData()
        return period if isinstance(period, PeriodOut) else None

    def selected_zone(self) -> str | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.table.item(rows[0].row(), 0)
        return item.text() if item is not None else None

    @Slot()
    def _update_buttons(self) -> None:
        enabled = self.selected_period() is not None and self.selected_zone() is not None
        self.report_button.setEnabled(enabled)
        self.export_button.setEnabled(enabled)

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    # --- betöltés --------------------------------------------------------------------------

    @Slot()
    def load_periods(self) -> None:
        self._show_error("")
        self.refresh_button.setEnabled(False)
        worker = Worker(self.api.get_periods, self.token)
        worker.signals.finished.connect(self._on_periods_loaded)
        worker.signals.error.connect(self._on_error)
        QThreadPool.globalInstance().start(worker)

    @Slot(object)
    def _on_periods_loaded(self, periods: list[PeriodOut]) -> None:
        previous = self.selected_period()
        self.period_combo.blockSignals(True)
        self.period_combo.clear()
        for period in periods:
            state = {"ACTIVE": "aktív", "CLOSED": "lezárt"}.get(period.state, "tervezet")
            self.period_combo.addItem(f"{period.name} ({state})", period)
        self.period_combo.blockSignals(False)

        if not periods:
            self.table.setRowCount(0)
            self.stack.setCurrentWidget(self.empty_label)
            self.refresh_button.setEnabled(True)
            self._update_buttons()
            return

        self.stack.setCurrentWidget(self.table)
        # frissítés után ugyanaz marad kiválasztva; különben az aktív, ha nincs, a legújabb
        # (a szerver a legújabbat adja elöl)
        chosen = next((p for p in periods if previous and p.id == previous.id), None)
        chosen = chosen or next((p for p in periods if p.state == "ACTIVE"), periods[0])
        self.period_combo.blockSignals(True)
        self.period_combo.setCurrentIndex(periods.index(chosen))
        self.period_combo.blockSignals(False)
        self.load_overview()

    @Slot()
    def load_overview(self) -> None:
        period = self.selected_period()
        if period is None:
            return
        self._show_error("")
        self.refresh_button.setEnabled(False)
        worker = Worker(self.api.get_overview, self.token, period.id)
        worker.signals.finished.connect(self._on_overview_loaded)
        worker.signals.error.connect(self._on_error)
        # időszakváltáskor a korábbi, később beérkező válasz ne írja felül az újat
        self._latest_load = worker.signals
        QThreadPool.globalInstance().start(worker)

    @Slot(object)
    def _on_overview_loaded(self, overview: PeriodOverview) -> None:
        if self.sender() is not self._latest_load:
            return
        selected = self.selected_zone()
        self.table.setRowCount(len(overview.zones))
        for row, zone in enumerate(overview.zones):
            summary = zone.summary
            self.table.setItem(row, 0, QTableWidgetItem(zone.zone_code))
            values = (
                summary.expected_assets,
                summary.found,
                summary.missing,
                summary.partial,
                summary.surplus,
            )
            for column, value in enumerate(values, start=1):
                self.table.setItem(row, column, _number_item(str(value)))
            self.table.setItem(row, 6, _number_item(_percent(summary.progress_percent)))
            if zone.zone_code == selected:
                self.table.selectRow(row)
        self.refresh_button.setEnabled(True)
        self._update_buttons()

    @Slot(str)
    def _on_error(self, message: str) -> None:
        self._show_error(message)
        self.refresh_button.setEnabled(True)
        self._update_buttons()

    # --- letöltések ------------------------------------------------------------------------

    @Slot()
    def download_report(self) -> None:
        period, zone_code = self.selected_period(), self.selected_zone()
        if period is None or zone_code is None:
            return
        period_id: UUID = period.id
        save_download(
            self,
            "Leltári riport mentése",
            f"leltari-riport-{_report_year(period)}-{zone_code}.xlsx",
            "Excel-munkafüzet (*.xlsx)",
            lambda path: self.api.download_report(self.token, period_id, zone_code, path),
        )

    @Slot()
    def export_zone(self) -> None:
        zone_code = self.selected_zone()
        if zone_code is None:
            return
        save_asset_export(self, self.api, self.token, AssetFilter(zone=zone_code))
