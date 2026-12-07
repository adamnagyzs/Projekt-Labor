import json
import math
import os
import sys
from decimal import Decimal
from pathlib import Path

import qdarktheme
from leltariv_contracts.assets import STATUS_LABELS
from leltariv_contracts.auth import ROLE_LABELS, LoginRequest, can
from leltariv_contracts.filters import AssetFilter
from PySide6.QtCore import (
    QAbstractTableModel,
    QDate,
    QPoint,
    QSettings,
    QSortFilterProxyModel,
    Qt,
    QThreadPool,
)
from PySide6.QtGui import QAction, QFont, QIntValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from leltariv_client.api import HttpApiClient
from leltariv_client.asset_edit_dialog import AssetEditDialog
from leltariv_client.dialogs import AssetDetailDialog
from leltariv_client.downloads import print_labels, save_asset_export
from leltariv_client.pages.admin import AdminPage
from leltariv_client.pages.comparison import ComparisonPage
from leltariv_client.pages.overview import OverviewPage
from leltariv_client.pages.reports import ReportsPage
from leltariv_client.pages.rooms import RoomsPage
from leltariv_client.pages.scanning import ScanningPage
from leltariv_client.worker import Worker

#: hány sor jöjjön egy lapon. A szerver 100-ban maximálja.
PAGE_SIZE = 50

#: jobbra igazított oszlopok (mennyiség, bruttó érték) — a számok így olvashatók össze
NUMERIC_COLUMNS = frozenset({5, 11})

#: tabuláris számjegyekkel szedett oszlopok: eszközszám, alszám, leltárszám, mennyiség, érték
MONOSPACE_COLUMNS = frozenset({0, 1, 3, 5, 11})

#: az oszlopválasztó beállítása: a rejtett oszlopok NEVE, hogy egy új oszlop ne keverje össze
SETTINGS_ORG = "Leltariv"
SETTINGS_APP = "Kliens"
HIDDEN_COLUMNS_KEY = "eszkozlista/rejtett_oszlopok"
DEFAULT_HIDDEN_COLUMNS = ("Bruttó érték", "Gyári szám")

#: a Leltári eredmény választója; a szöveg a felületé, az adat a szerveré
PERIOD_RESULTS = (
    ("Mind", None),
    ("Megtalált", "FOUND"),
    ("Részleges", "PARTIAL"),
    ("Hiányzik", "MISSING"),
    ("Többlet", "SURPLUS"),
)

#: a dátummezők minimuma: ez jelenti, hogy nincs szűrő (a mező ilyenkor „—”-t mutat)
NO_DATE = QDate(1900, 1, 1)

EMPTY_LIST_TEXT = (
    "Nincs a szűrőknek megfelelő eszköz. Lazíts a szűrőkön, "
    "vagy a Szűrők törlése gombbal kezdd újra."
)


def client_settings() -> QSettings:
    """A kliens beállításai. INI-fájl minden rendszeren, így a teszt QSettings.setPath-szal
    ideiglenes mappába irányíthatja (Windowson a natív formátum a registry lenne)."""
    return QSettings(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, SETTINGS_ORG, SETTINGS_APP
    )


def format_value(value: Decimal | None) -> str:
    """Ezres tagolással, „Ft” nélkül (a fejléc mondja meg); tört forint nincs."""
    if value is None:
        return ""
    return f"{value:,.0f}".replace(",", "\u00a0")


def get_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".config"
    config_dir = base / "Leltariv"
    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir / "config.json"


class AssetTableModel(QAbstractTableModel):
    def __init__(self, data=None):
        super().__init__()
        self._data = data or []
        self.headers = [
            "Eszközszám",
            "Alszám",
            "Megnevezés",
            "Leltárszám",
            "Körzet",
            "Mennyiség",
            "Aktiválva",
            "Gyári szám",
            "Típus",
            "Felelős",
            "Állapot",
            "Bruttó érték",
        ]

    def data(self, index, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item = self._data[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            status_text = (
                STATUS_LABELS.get(item.status, item.status) if hasattr(item, "status") else "Aktív"
            )
            vals = [
                item.asset_number,
                str(item.sub_number),
                item.name,
                item.inventory_number or "-",
                item.zone_code,
                str(item.quantity),
                str(item.activated_on) if item.activated_on else "-",
                item.serial_number or "-",
                item.asset_type or "",
                item.responsible or "",
                status_text,
                format_value(item.gross_value),
            ]
            return vals[col]

        if role == Qt.ItemDataRole.TextAlignmentRole and col in NUMERIC_COLUMNS:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        if role == Qt.ItemDataRole.FontRole and col in MONOSPACE_COLUMNS:
            font = QFont("Consolas" if sys.platform == "win32" else "Monospace")
            font.setStyleHint(QFont.StyleHint.Monospace)
            return font
        return None

    def rowCount(self, parent=None):
        return len(self._data)

    def columnCount(self, parent=None):
        return len(self.headers)

    def headerData(self, section, orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]
        return None

    def item_at(self, row: int):
        return self._data[row]

    def update_data(self, new_data):
        self.beginResetModel()
        self._data = new_data
        self.endResetModel()


class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Leltárív - Bejelentkezés")
        self.setFixedSize(350, 250)

        self.config_path = get_config_path()
        # 127.0.0.1, nem localhost: Windowson a localhost előbb IPv6-on próbál, és minden
        # új kapcsolat (5 mp tétlenség után) 2 másodpercet vár, mielőtt IPv4-re vált.
        saved_url = "http://127.0.0.1:8000"
        saved_email = ""
        if self.config_path.exists():
            try:
                conf = json.loads(self.config_path.read_text())
                saved_url = conf.get("url", saved_url)
                saved_email = conf.get("email", saved_email)
            except (OSError, ValueError):
                # sérült vagy olvashatatlan config: az alapértelmezésekkel indulunk
                pass

        layout = QVBoxLayout(self)
        self.url_input = QLineEdit(saved_url)
        self.email_input = QLineEdit(saved_email)
        self.pwd_input = QLineEdit()
        self.pwd_input.setEchoMode(QLineEdit.EchoMode.Password)

        layout.addWidget(QLabel("Szerver címe:"))
        layout.addWidget(self.url_input)
        layout.addWidget(QLabel("E-mail:"))
        layout.addWidget(self.email_input)
        layout.addWidget(QLabel("Jelszó:"))
        layout.addWidget(self.pwd_input)

        self.btn = QPushButton("Bejelentkezés")
        self.btn.clicked.connect(self.accept)
        layout.addWidget(self.btn)

    def save_config(self):
        self.config_path.write_text(
            json.dumps({"url": self.url_input.text(), "email": self.email_input.text()})
        )


class MainWindow(QMainWindow):
    def __init__(self, api, token, user_name, role):
        super().__init__()
        self.api = api
        self.token = token
        self.role = role
        self.current_page = 1
        self.setWindowTitle("Leltárív Kliens")
        self.resize(1200, 768)

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        h_layout = QHBoxLayout(main_widget)

        self.nav_list = QListWidget()
        self.nav_list.setFixedWidth(200)
        for item in [
            "Áttekintés",
            "Eszközök",
            "Leltározás",
            "Helyiségek",
            "Összehasonlítás",
            "Riportok",
            "Adminisztráció",
        ]:
            self.nav_list.addItem(item)

        # A sorrend nem változik: a tiltott menüpontokat csak elrejtjük, így az index marad.
        if not can(role, "scan"):
            self.nav_list.item(2).setHidden(True)
        if not can(role, "admin"):
            self.nav_list.item(6).setHidden(True)

        h_layout.addWidget(self.nav_list)

        v_layout = QVBoxLayout()
        role_label = ROLE_LABELS.get(role, role)
        self.header_label = QLabel(f"Bejelentkezve: {user_name} ({role_label})")
        self.header_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        v_layout.addWidget(self.header_label)

        # A menü és a stack sorrendje azonos: 0 Áttekintés, 1 Eszközök, 2 Leltározás,
        # 3 Helyiségek, 4 Összehasonlítás, 5 Riportok, 6 Adminisztráció.
        self.stack = QStackedWidget()
        self.overview_page = OverviewPage(api, token)
        self.asset_page = self.create_asset_page()
        self.scanning_page = ScanningPage(api, token)
        self.rooms_page = RoomsPage(api, token)
        self.comparison_page = ComparisonPage(api, token)
        self.reports_page = ReportsPage(api, token, role)
        self.admin_page = AdminPage(api, token)
        self.admin_page.data_changed.connect(self.reload_data)

        self.stack.addWidget(self.overview_page)
        self.stack.addWidget(self.asset_page)
        self.stack.addWidget(self.scanning_page)
        self.stack.addWidget(self.rooms_page)
        self.stack.addWidget(self.comparison_page)
        self.stack.addWidget(self.reports_page)
        self.stack.addWidget(self.admin_page)

        v_layout.addWidget(self.stack)
        h_layout.addLayout(v_layout)

        self.nav_list.currentRowChanged.connect(self.on_nav_changed)
        self.nav_list.setCurrentRow(0)
        self.stack.setCurrentIndex(0)

        self.load_zones()
        self.load_metadata()

    def mark_read_only(self) -> None:
        """A rögzített pillanatképet nézzük: feltűnően jelezzük, hogy ez nem az élő adat."""
        self.setWindowTitle("Leltárív Kliens — RÖGZÍTETT PILLANATKÉP (csak olvasható)")
        self.header_label.setText(
            "RÖGZÍTETT PILLANATKÉP, csak olvasható · " + self.header_label.text()
        )
        self.header_label.setStyleSheet("color: #b03a2e; font-weight: bold;")

    def on_nav_changed(self, i: int):
        if i >= 0:
            self.stack.setCurrentIndex(i)

    def reload_data(self):
        # Import vagy visszatöltés után a körzetek, típusok, felelősök és időszakok is változhattak.
        for combo in (
            self.zone_combo,
            self.room_combo,
            self.type_combo,
            self.person_combo,
            self.status_combo,
            self.period_combo,
        ):
            combo.blockSignals(True)
            combo.clear()
            if combo is self.status_combo:
                combo.addItem("Mind", None)
                for st, lbl in STATUS_LABELS.items():
                    combo.addItem(lbl, st)
                combo.setCurrentIndex(1)  # Alapból Aktív
            else:
                combo.addItem("Mind", None)
            combo.blockSignals(False)
        self.room_combo.setEnabled(False)
        self._set_period_filter_enabled(False)
        self.load_metadata()
        self.load_zones()  # a végén az első oldalt is újra kéri

    def create_asset_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        filter_layout = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Keresés...")
        self.search_input.textChanged.connect(self.trigger_search)

        # Hol keressen a kereső; az adat a szerver `field` paramétere.
        self.search_field = QComboBox()
        for label, value in (
            ("Mindenhol", "mind"),
            ("Megnevezés", "nev"),
            ("Leltárszám", "LELTARSZAM"),
            ("Eszközszám", "ESZKOZSZAM"),
            ("Gyári szám", "GYARI_SZAM"),
        ):
            self.search_field.addItem(label, value)
        self.search_field.currentIndexChanged.connect(self.trigger_search)

        self.zone_combo = QComboBox()
        self.zone_combo.addItem("Mind")
        self.zone_combo.currentTextChanged.connect(self.on_zone_changed)

        # Új szűrők: Típus, Helyiség, Felelős
        self.type_combo = QComboBox()
        self.type_combo.addItem("Mind", None)
        self.type_combo.currentIndexChanged.connect(self.trigger_search)

        self.room_combo = QComboBox()
        self.room_combo.addItem("Mind", None)
        self.room_combo.setEnabled(False)
        self.room_combo.currentIndexChanged.connect(self.trigger_search)

        self.person_combo = QComboBox()
        # A szűrők a teljes nevet mutassák, ne csak az elejét („Teszt").
        for combo in (self.type_combo, self.room_combo, self.person_combo):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.setMinimumContentsLength(10)
        self.person_combo.addItem("Mind", None)
        self.person_combo.currentIndexChanged.connect(self.trigger_search)

        # Új státusz szűrő — Alapból „Aktív”
        self.status_combo = QComboBox()
        self.status_combo.addItem("Mind", None)
        for st, lbl in STATUS_LABELS.items():
            self.status_combo.addItem(lbl, st)
        # Aktív beállítása alapértelmezettnek ("ACTIVE")
        for idx in range(self.status_combo.count()):
            if self.status_combo.itemData(idx) == "ACTIVE":
                self.status_combo.setCurrentIndex(idx)
                break
        self.status_combo.currentIndexChanged.connect(self.trigger_search)

        self.main_only_cb = QCheckBox("Csak főeszközök")
        self.multi_only_cb = QCheckBox("Csak többdarabos")
        self.main_only_cb.toggled.connect(self.trigger_search)
        self.multi_only_cb.toggled.connect(self.trigger_search)

        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("Részletes szűrés")
        self.advanced_toggle.setCheckable(True)

        filter_layout.addWidget(QLabel("Körzet:"))
        filter_layout.addWidget(self.zone_combo)
        filter_layout.addWidget(QLabel("Helyiség:"))
        filter_layout.addWidget(self.room_combo)
        filter_layout.addWidget(QLabel("Típus:"))
        filter_layout.addWidget(self.type_combo)
        filter_layout.addWidget(QLabel("Felelős:"))
        filter_layout.addWidget(self.person_combo)
        filter_layout.addWidget(QLabel("Állapot:"))
        filter_layout.addWidget(self.status_combo)
        filter_layout.addWidget(self.main_only_cb)
        filter_layout.addWidget(self.multi_only_cb)
        filter_layout.addWidget(self.search_field)
        filter_layout.addWidget(self.search_input)
        filter_layout.addWidget(self.advanced_toggle)
        layout.addLayout(filter_layout)

        self.advanced_panel = self._create_advanced_panel()
        self.advanced_panel.hide()
        self.advanced_toggle.toggled.connect(self.advanced_panel.setVisible)
        layout.addWidget(self.advanced_panel)

        self.table = QTableView()
        self.model = AssetTableModel()

        # A proxy csak rendez. Szűrni a szerver szűr, mert az a megnevezés mellett a
        # kódokban is keres — a proxy viszont csak a megnevezés oszlopot látja, tehát
        # egy leltárszámra keresve kidobná a szerver találatait.
        self.proxy_model = QSortFilterProxyModel()
        self.proxy_model.setSourceModel(self.model)

        self.table.setModel(self.proxy_model)
        self.table.setSortingEnabled(True)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self.show_column_menu)
        self._restore_hidden_columns()

        self.empty_list_label = QLabel(EMPTY_LIST_TEXT, alignment=Qt.AlignmentFlag.AlignCenter)
        self.empty_list_label.setWordWrap(True)
        self.list_stack = QStackedWidget()
        self.list_stack.addWidget(self.table)
        self.list_stack.addWidget(self.empty_list_label)
        layout.addWidget(self.list_stack)

        footer = QHBoxLayout()
        self.status_label = QLabel("Adatok betöltése folyamatban...")

        self.new_asset_button = QPushButton("Új eszköz…")
        self.new_asset_button.clicked.connect(self.on_new_asset)
        self.new_asset_button.setVisible(can(self.role, "asset.edit"))

        self.export_button = QPushButton("Exportálás…")
        self.export_button.clicked.connect(self.on_export_assets)

        self.print_labels_button = QPushButton("Címke nyomtatása…")
        self.print_labels_button.clicked.connect(self.on_print_labels)
        self.print_labels_button.setVisible(can(self.role, "label"))
        self.print_labels_button.setEnabled(False)

        self.prev_button = QPushButton("← Előző")
        self.next_button = QPushButton("Következő →")
        self.prev_button.clicked.connect(self.go_previous_page)
        self.next_button.clicked.connect(self.go_next_page)
        self.prev_button.setEnabled(False)
        self.next_button.setEnabled(False)

        footer.addWidget(self.status_label)
        footer.addStretch()
        footer.addWidget(self.new_asset_button)
        footer.addWidget(self.export_button)
        footer.addWidget(self.print_labels_button)
        footer.addWidget(self.prev_button)
        footer.addWidget(self.next_button)
        layout.addLayout(footer)

        self.table.doubleClicked.connect(self.on_row_double_clicked)
        self.table.selectionModel().selectionChanged.connect(self.update_selection_buttons)
        return page

    def _create_advanced_panel(self) -> QWidget:
        panel = QWidget()
        rows = QVBoxLayout(panel)
        rows.setContentsMargins(0, 4, 0, 4)

        row1 = QHBoxLayout()
        self.value_min_input = QLineEdit()
        self.value_min_input.setPlaceholderText("tól")
        self.value_min_input.setValidator(QIntValidator(0, 10**9, self.value_min_input))
        self.value_min_input.setMaximumWidth(110)
        self.value_min_input.editingFinished.connect(self.trigger_search)

        self.value_max_input = QLineEdit()
        self.value_max_input.setPlaceholderText("ig")
        self.value_max_input.setValidator(QIntValidator(0, 10**9, self.value_max_input))
        self.value_max_input.setMaximumWidth(110)
        self.value_max_input.editingFinished.connect(self.trigger_search)

        self.activated_from_edit = self._make_optional_date()
        self.activated_to_edit = self._make_optional_date()

        self.no_responsible_cb = QCheckBox("Csak felelős nélküliek")
        self.no_responsible_cb.toggled.connect(self.trigger_search)

        row1.addWidget(QLabel("Bruttó érték:"))
        row1.addWidget(self.value_min_input)
        row1.addWidget(QLabel("–"))
        row1.addWidget(self.value_max_input)
        row1.addWidget(QLabel("Ft"))
        row1.addSpacing(12)
        row1.addWidget(QLabel("Aktiválás:"))
        row1.addWidget(self.activated_from_edit)
        row1.addWidget(QLabel("–"))
        row1.addWidget(self.activated_to_edit)
        row1.addSpacing(12)
        row1.addWidget(self.no_responsible_cb)
        row1.addStretch()
        rows.addLayout(row1)

        row2 = QHBoxLayout()
        self.period_combo = QComboBox()
        self.period_combo.addItem("Mind", None)
        self.period_combo.setEnabled(False)
        self.period_combo.currentIndexChanged.connect(self.trigger_search)

        self.period_result_combo = QComboBox()
        for label, value in PERIOD_RESULTS:
            self.period_result_combo.addItem(label, value)
        self.period_result_combo.setEnabled(False)
        self.period_result_combo.currentIndexChanged.connect(self.trigger_search)

        self.clear_filters_button = QPushButton("Szűrők törlése")
        self.clear_filters_button.clicked.connect(self.clear_filters)

        row2.addWidget(QLabel("Időszak:"))
        row2.addWidget(self.period_combo)
        row2.addWidget(QLabel("Eredmény:"))
        row2.addWidget(self.period_result_combo)
        row2.addStretch()
        row2.addWidget(self.clear_filters_button)
        rows.addLayout(row2)
        return panel

    def _make_optional_date(self) -> QDateEdit:
        edit = QDateEdit()
        edit.setCalendarPopup(True)
        edit.setMinimumDate(NO_DATE)
        edit.setSpecialValueText("—")
        edit.setDate(NO_DATE)
        edit.dateChanged.connect(self.trigger_search)
        return edit

    def _set_period_filter_enabled(self, enabled: bool) -> None:
        self.period_combo.setEnabled(enabled)
        self.period_result_combo.setEnabled(enabled)
        if not enabled:
            self.period_combo.blockSignals(True)
            self.period_result_combo.blockSignals(True)
            self.period_combo.setCurrentIndex(0)
            self.period_result_combo.setCurrentIndex(0)
            self.period_combo.blockSignals(False)
            self.period_result_combo.blockSignals(False)

    def clear_filters(self) -> None:
        """Minden régi és részletes szűrőt visszaállít az alapértékre (Állapot: Aktív)."""
        combos = (
            self.search_field,
            self.zone_combo,
            self.room_combo,
            self.type_combo,
            self.person_combo,
            self.status_combo,
            self.period_combo,
            self.period_result_combo,
        )
        widgets = (
            *combos,
            self.search_input,
            self.main_only_cb,
            self.multi_only_cb,
            self.value_min_input,
            self.value_max_input,
            self.activated_from_edit,
            self.activated_to_edit,
            self.no_responsible_cb,
        )
        for widget in widgets:
            widget.blockSignals(True)

        self.search_input.clear()
        self.search_field.setCurrentIndex(0)
        self.zone_combo.setCurrentIndex(0)
        self.room_combo.clear()
        self.room_combo.addItem("Mind", None)
        self.room_combo.setEnabled(False)
        self.type_combo.setCurrentIndex(0)
        self.person_combo.setCurrentIndex(0)
        for idx in range(self.status_combo.count()):
            if self.status_combo.itemData(idx) == "ACTIVE":
                self.status_combo.setCurrentIndex(idx)
                break
        self.main_only_cb.setChecked(False)
        self.multi_only_cb.setChecked(False)

        self.value_min_input.clear()
        self.value_max_input.clear()
        self.activated_from_edit.setDate(NO_DATE)
        self.activated_to_edit.setDate(NO_DATE)
        self.no_responsible_cb.setChecked(False)
        self.period_combo.setCurrentIndex(0)
        self.period_result_combo.setCurrentIndex(0)
        self.period_combo.setEnabled(False)
        self.period_result_combo.setEnabled(False)

        for widget in widgets:
            widget.blockSignals(False)

        self.trigger_search()

    def _active_advanced_count(self, filters: AssetFilter) -> int:
        count = 0
        if filters.value_min is not None or filters.value_max is not None:
            count += 1
        if filters.activated_from is not None or filters.activated_to is not None:
            count += 1
        if filters.no_responsible:
            count += 1
        if filters.period_id is not None and filters.period_result is not None:
            count += 1
        return count

    def update_advanced_badge(self) -> None:
        count = self._active_advanced_count(self.current_filter())
        text = f"Részletes szűrés ({count})" if count else "Részletes szűrés"
        self.advanced_toggle.setText(text)

    def _restore_hidden_columns(self) -> None:
        settings = client_settings()
        if settings.contains(HIDDEN_COLUMNS_KEY):
            raw = settings.value(HIDDEN_COLUMNS_KEY)
            if raw is None or raw == "":
                hidden: set[str] = set()
            elif isinstance(raw, str):
                hidden = {raw}
            else:
                hidden = {str(name) for name in raw if name}  # type: ignore[union-attr]
        else:
            hidden = set(DEFAULT_HIDDEN_COLUMNS)

        # Ha minden oszlop rejtett lenne (pl. sérült beállítás), az elsőt visszahozzuk.
        if len(hidden) >= len(self.model.headers):
            hidden.discard(self.model.headers[0])

        for i, title in enumerate(self.model.headers):
            self.table.setColumnHidden(i, title in hidden)

    def _save_hidden_columns(self) -> None:
        hidden = [
            title for i, title in enumerate(self.model.headers) if self.table.isColumnHidden(i)
        ]
        settings = client_settings()
        settings.setValue(HIDDEN_COLUMNS_KEY, hidden)
        settings.sync()

    def set_column_hidden(self, column: int, hidden: bool) -> None:
        visible = sum(1 for i in range(len(self.model.headers)) if not self.table.isColumnHidden(i))
        if hidden and visible <= 1 and not self.table.isColumnHidden(column):
            return
        self.table.setColumnHidden(column, hidden)
        self._save_hidden_columns()

    def show_column_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        visible_count = sum(
            1 for i in range(len(self.model.headers)) if not self.table.isColumnHidden(i)
        )
        for i, title in enumerate(self.model.headers):
            action = QAction(title, menu)
            action.setCheckable(True)
            is_visible = not self.table.isColumnHidden(i)
            action.setChecked(is_visible)
            if is_visible and visible_count <= 1:
                action.setEnabled(False)
            action.triggered.connect(
                lambda checked, col=i: self.set_column_hidden(col, not checked)
            )
            menu.addAction(action)
        menu.exec(self.table.horizontalHeader().mapToGlobal(pos))

    def selected_asset_ids(self):
        return [
            self.model.item_at(self.proxy_model.mapToSource(idx).row()).id
            for idx in self.table.selectionModel().selectedRows()
        ]

    def update_selection_buttons(self) -> None:
        self.print_labels_button.setEnabled(bool(self.selected_asset_ids()))

    def on_new_asset(self) -> None:
        dialog = AssetEditDialog(self.api, self.token, None, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.load_page()

    def on_export_assets(self) -> None:
        save_asset_export(self, self.api, self.token, self.current_filter())

    def on_print_labels(self) -> None:
        ids = self.selected_asset_ids()
        if ids:
            print_labels(self, self.api, self.token, ids)

    def on_zone_changed(self):
        zone_code = self.zone_combo.currentText()
        self.room_combo.clear()
        self.room_combo.addItem("Mind", None)
        if zone_code == "Mind" or not zone_code:
            self.room_combo.setEnabled(False)
            self._set_period_filter_enabled(False)
        else:
            self.room_combo.setEnabled(True)
            self._set_period_filter_enabled(True)
            self.load_rooms(zone_code)
        self.trigger_search()

    def trigger_search(self):
        self.update_advanced_badge()
        self.current_page = 1
        self.load_page()

    def on_row_double_clicked(self, index):
        source_index = self.proxy_model.mapToSource(index)
        item = self.model.item_at(source_index.row())
        dlg = AssetDetailDialog(self.api, self.token, item.id, self, role=self.role)
        dlg.exec()
        # Csak akkor töltünk újra, ha az adatlapon mentettek: a Típus és Felelős oszlop változott.
        if dlg.saved:
            self.load_page()

    def go_previous_page(self):
        if self.current_page > 1:
            self.current_page -= 1
            self.load_page()

    def go_next_page(self):
        self.current_page += 1
        self.load_page()

    def current_filter(self) -> AssetFilter:
        """Az összes szűrőmezőből összerakott szűrő; a lista és az export is ezt küldi."""
        zone_text = self.zone_combo.currentText()
        zone = zone_text if zone_text and zone_text != "Mind" else None

        min_text = self.value_min_input.text().strip()
        max_text = self.value_max_input.text().strip()

        act_from = self.activated_from_edit.date()
        act_to = self.activated_to_edit.date()

        # Leltári eredményt a szerver csak körzettel és időszakkal együtt fogad el (különben 422).
        period_id = self.period_combo.currentData() if zone is not None else None
        period_result = (
            self.period_result_combo.currentData()
            if zone is not None and period_id is not None
            else None
        )

        return AssetFilter(
            zone=zone,
            q=self.search_input.text() or None,
            field=self.search_field.currentData(),
            asset_type_id=self.type_combo.currentData(),
            room_id=self.room_combo.currentData(),
            person_id=self.person_combo.currentData(),
            status=self.status_combo.currentData(),
            main_only=self.main_only_cb.isChecked(),
            multi_only=self.multi_only_cb.isChecked(),
            value_min=Decimal(min_text) if min_text else None,
            value_max=Decimal(max_text) if max_text else None,
            activated_from=act_from.toPython() if act_from > NO_DATE else None,  # type: ignore[arg-type]
            activated_to=act_to.toPython() if act_to > NO_DATE else None,  # type: ignore[arg-type]
            no_responsible=self.no_responsible_cb.isChecked(),
            period_id=period_id,
            period_result=period_result,
        )

    def load_page(self):
        self.status_label.setText("Adatok betöltése folyamatban...")
        self.prev_button.setEnabled(False)
        self.next_button.setEnabled(False)

        worker = Worker(
            self.api.get_assets, self.token, self.current_filter(), self.current_page, PAGE_SIZE
        )
        worker.signals.finished.connect(self.on_assets_loaded)
        worker.signals.error.connect(self.on_error)
        self.latest_load = worker.signals
        QThreadPool.globalInstance().start(worker)

    def load_zones(self):
        worker = Worker(self.api.get_zones, self.token)
        worker.signals.finished.connect(self.on_zones_loaded)
        worker.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(worker)

    def load_metadata(self):
        # Típusok betöltése
        t_worker = Worker(self.api.get_asset_types, self.token)
        t_worker.signals.finished.connect(self.on_asset_types_loaded)
        QThreadPool.globalInstance().start(t_worker)

        # Felelősök betöltése
        p_worker = Worker(self.api.get_persons, self.token)
        p_worker.signals.finished.connect(self.on_persons_loaded)
        QThreadPool.globalInstance().start(p_worker)

        # Időszakok betöltése (a részletes szűrés Leltári eredmény mezőjéhez)
        per_worker = Worker(self.api.get_periods, self.token)
        per_worker.signals.finished.connect(self.on_periods_loaded)
        QThreadPool.globalInstance().start(per_worker)

    def load_rooms(self, zone_code: str):
        worker = Worker(self.api.get_rooms, self.token, zone_code)
        worker.signals.finished.connect(self.on_rooms_loaded)
        QThreadPool.globalInstance().start(worker)

    def on_zones_loaded(self, zones):
        for z in zones:
            self.zone_combo.addItem(z.code)
        # A körzetek hozzáadása nem váltja meg a „Mind" kijelölést, így az on_zone_changed
        # nem fut le: az első oldalt itt kell kérni, különben belépés után üres a lista.
        self.trigger_search()

    def on_asset_types_loaded(self, types):
        for t in types:
            self.type_combo.addItem(t.name, t.id)

    def on_persons_loaded(self, persons):
        for p in persons:
            self.person_combo.addItem(p.name, p.id)

    def on_periods_loaded(self, periods):
        self.period_combo.blockSignals(True)
        for p in periods:
            self.period_combo.addItem(p.name, p.id)
        self.period_combo.blockSignals(False)

    def on_rooms_loaded(self, rooms):
        for r in rooms:
            self.room_combo.addItem(r.label, r.id)

    def on_assets_loaded(self, page_data):
        # Gépelés vagy szűrőváltás közben több kérés is úton lehet, és nem sorrendben
        # érnek vissza: csak a legutoljára elküldött válaszát mutatjuk.
        if self.sender() is not self.latest_load:
            return
        self.model.update_data(page_data.items)
        self.update_selection_buttons()

        shown = len(page_data.items)
        total = page_data.total
        last_page = max(1, math.ceil(total / page_data.page_size))

        if total == 0:
            self.status_label.setText("Nincs találat.")
            self.list_stack.setCurrentWidget(self.empty_list_label)
        else:
            self.list_stack.setCurrentWidget(self.table)
            first_row = (page_data.page - 1) * page_data.page_size + 1
            self.status_label.setText(
                f"{first_row}–{first_row + shown - 1}. sor a(z) {total}-ből"
                f"  ·  {page_data.page}. oldal / {last_page}"
            )

        self.prev_button.setEnabled(page_data.page > 1)
        self.next_button.setEnabled(page_data.page < last_page)

    def on_error(self, err_msg):
        QMessageBox.critical(self, "Hiba", f"Hálózati hiba történt:\n{err_msg}")
        self.status_label.setText("Hiba az adatok betöltésekor.")
        self.prev_button.setEnabled(self.current_page > 1)
        self.next_button.setEnabled(True)


def main():
    app = QApplication(sys.argv)
    qdarktheme.setup_theme("auto")

    # Hibás belépés után az ablak visszajön (cím és e-mail marad, a jelszó törlődik);
    # csak a Mégse lép ki. Különben egy elgépelt jelszó az indítóval a szervert is leállítaná.
    dialog = LoginDialog()
    while dialog.exec() == QDialog.DialogCode.Accepted:
        dialog.save_config()
        api = HttpApiClient(dialog.url_input.text())
        try:
            req = LoginRequest(email=dialog.email_input.text(), password=dialog.pwd_input.text())
            resp = api.login(req)
        except Exception as e:
            QMessageBox.critical(dialog, "Belépési hiba", str(e))
            dialog.pwd_input.clear()
            dialog.pwd_input.setFocus()
            continue

        window = MainWindow(api, resp.access_token, resp.display_name, resp.role)
        if api.is_read_only():
            window.mark_read_only()
        window.show()
        sys.exit(app.exec())


if __name__ == "__main__":
    main()
