"""Az Áttekintés oldal: az aktív (vagy legutóbbi) időszak körzetei folyamatjelzővel."""

from datetime import UTC, datetime

from leltariv_contracts.inventory import PeriodOut, PeriodOverview
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from leltariv_client.worker import Worker

COLUMNS = [
    "Körzet",
    "Készültség",
    "Megtalált",
    "Hiányzik",
    "Többlet",
    "Ismeretlen kód",
    "Más körzetből",
    "Utolsó beolvasás",
]

NO_PERIOD_TEXT = "Még nincs leltári időszak. Az Adminisztráció oldalon nyitható."


def pick_period(periods: list[PeriodOut]) -> PeriodOut | None:
    """Az aktív időszak; ha nincs, a legutóbb nyitott."""
    active = [p for p in periods if p.state == "ACTIVE"]
    if active:
        return active[0]
    return max(
        periods,
        key=lambda p: p.opened_at or datetime.min.replace(tzinfo=UTC),
        default=None,
    )


def format_local(at: datetime | None) -> str:
    """Helyi időben, ÉÉÉÉ.HH.NN ÓÓ:PP alakban; ha nincs, gondolatjel."""
    return at.astimezone().strftime("%Y.%m.%d %H:%M") if at else "—"


def period_title(period: PeriodOut) -> str:
    if period.state == "ACTIVE":
        return f"{period.name} · aktív"
    closed = f" {period.closed_at.astimezone():%Y.%m.%d.}" if period.closed_at else ""
    return f"{period.name} · lezárva{closed}"


def _number_item(value: int) -> QTableWidgetItem:
    item = QTableWidgetItem(str(value))
    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


class OverviewPage(QWidget):
    def __init__(self, api, token: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.api = api
        self.token = token
        self._latest_load: object | None = None

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        self.title_label = QLabel("Áttekintés")
        font = self.title_label.font()
        font.setPointSize(font.pointSize() + 4)
        font.setBold(True)
        self.title_label.setFont(font)
        self.refresh_button = QPushButton("Frissítés")
        self.refresh_button.clicked.connect(self.refresh)
        top.addWidget(self.title_label)
        top.addStretch()
        top.addWidget(self.refresh_button)
        layout.addLayout(top)

        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color: red;")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        self.empty_label = QLabel(NO_PERIOD_TEXT, alignment=Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)

        # A táblázat és az üres mondat ugyanazon a helyen váltja egymást.
        self.body = QStackedWidget()
        self.body.addWidget(self.table)
        self.body.addWidget(self.empty_label)
        layout.addWidget(self.body)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        self.refresh_button.setEnabled(False)
        self.error_label.hide()
        self._start(Worker(self.api.get_periods, self.token), self.on_periods_loaded)

    def _start(self, worker: Worker, on_finished) -> None:
        worker.signals.finished.connect(on_finished)
        worker.signals.error.connect(self.on_error)
        # Gyors egymás utáni frissítésnél csak a legutóbbi válasz számít.
        self._latest_load = worker.signals
        QThreadPool.globalInstance().start(worker)

    def on_periods_loaded(self, periods: list[PeriodOut]) -> None:
        if self.sender() is not self._latest_load:
            return
        period = pick_period(periods)
        if period is None:
            self.title_label.setText("Áttekintés")
            self.table.setRowCount(0)
            self.body.setCurrentWidget(self.empty_label)
            self.refresh_button.setEnabled(True)
            return
        self._start(Worker(self.api.get_overview, self.token, period.id), self.on_overview_loaded)

    def on_overview_loaded(self, overview: PeriodOverview) -> None:
        if self.sender() is not self._latest_load:
            return
        self.refresh_button.setEnabled(True)
        self.title_label.setText(period_title(overview.period))
        self.body.setCurrentWidget(self.table)

        self.table.setRowCount(len(overview.zones))
        for row, zone in enumerate(overview.zones):
            summary = zone.summary
            percent = round(summary.progress_percent)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(percent)
            bar.setFormat(f"{percent}%")
            bar.setTextVisible(True)

            self.table.setItem(row, 0, QTableWidgetItem(zone.zone_code))
            self.table.setCellWidget(row, 1, bar)
            self.table.setItem(row, 2, _number_item(summary.found))
            self.table.setItem(row, 3, _number_item(summary.missing))
            self.table.setItem(row, 4, _number_item(summary.surplus))
            self.table.setItem(row, 5, _number_item(summary.unknown))
            self.table.setItem(row, 6, _number_item(summary.foreign))
            self.table.setItem(row, 7, QTableWidgetItem(format_local(zone.last_scan_at)))

    def on_error(self, message: str) -> None:
        if self.sender() is not self._latest_load:
            return
        self.refresh_button.setEnabled(True)
        self.error_label.setText(message)
        self.error_label.show()
