from uuid import UUID

from leltariv_contracts.assets import STATUS_LABELS
from leltariv_contracts.auth import can
from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from leltariv_client.asset_edit_dialog import AssetEditDialog
from leltariv_client.status_dialog import StatusDialog
from leltariv_client.worker import Worker


class AssetDetailDialog(QDialog):
    """Egy eszköz adatlapja: kódok, tartozékok, típus, felelős, állapot és előzmények."""

    def __init__(self, api, token, asset_id, parent=None, role=None):
        super().__init__(parent)
        self.api = api
        self.token = token
        self.asset_id = asset_id
        self.role = role
        self.loaded_accessories = []
        self.current_detail = None
        #: mentettek-e az adatlapon; a lista ebből tudja, kell-e újratöltenie
        self.saved = False
        #: az „Új típus…" után ezt a típust választjuk ki és mentjük, amikor a lista visszaér
        self.pending_type_id: int | None = None

        self.setWindowTitle("Eszköz adatlapja")
        self.resize(550, 750)

        layout = QVBoxLayout(self)
        info_layout = QHBoxLayout()
        self.info_label = QLabel("Adatok betöltése folyamatban...")
        info_layout.addWidget(self.info_label, 1)
        self.btn_edit = QPushButton("Szerkesztés…")
        self.btn_edit.clicked.connect(self.open_edit_dialog)
        info_layout.addWidget(self.btn_edit, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(info_layout)

        status_layout = QHBoxLayout()
        status_layout.addWidget(QLabel("<b>Állapot:</b>"))
        self.lbl_status = QLabel("Aktív")
        status_layout.addWidget(self.lbl_status)
        status_layout.addStretch()

        self.btn_change_status = QPushButton("Állapot módosítása…")
        self.btn_change_status.clicked.connect(self.open_status_dialog)
        status_layout.addWidget(self.btn_change_status)
        layout.addLayout(status_layout)

        room_layout = QHBoxLayout()
        room_layout.addWidget(QLabel("<b>Helyiség (aktív):</b>"))
        self.lbl_room = QLabel("még nem olvasták be")
        room_layout.addWidget(self.lbl_room)
        room_layout.addStretch()
        layout.addLayout(room_layout)

        type_layout = QHBoxLayout()
        self.type_combo = QComboBox()
        self.btn_save_type = QPushButton("Típus mentése")
        self.btn_save_type.clicked.connect(self.save_asset_type)
        self.btn_new_type = QPushButton("Új típus…")
        self.btn_new_type.clicked.connect(self.create_new_type)
        type_layout.addWidget(QLabel("Típus:"))
        type_layout.addWidget(self.type_combo, 1)
        type_layout.addWidget(self.btn_save_type)
        type_layout.addWidget(self.btn_new_type)
        layout.addLayout(type_layout)

        resp_layout = QHBoxLayout()
        self.resp_combo = QComboBox()
        self.btn_save_resp = QPushButton("Felelős mentése")
        self.btn_save_resp.clicked.connect(self.save_responsible)
        resp_layout.addWidget(QLabel("Felelős:"))
        resp_layout.addWidget(self.resp_combo, 1)
        resp_layout.addWidget(self.btn_save_resp)
        layout.addLayout(resp_layout)

        self.codes_table = QTableWidget(0, 3)
        self.codes_table.setHorizontalHeaderLabels(["Kód", "Típus", "Elsődleges"])
        self.codes_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(QLabel("Kódok:"))
        layout.addWidget(self.codes_table)

        self.accessories_list = QListWidget()
        self.accessories_list.itemDoubleClicked.connect(self.on_accessory_double_clicked)
        layout.addWidget(QLabel("Tartozékok (dupla kattintással megnyitható):"))
        layout.addWidget(self.accessories_list)

        layout.addWidget(QLabel("<b>Előzmények:</b>"))
        self.history_list = QListWidget()
        layout.addWidget(self.history_list)

        btn_close = QPushButton("Bezárás")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)

        can_edit = self.allowed("asset.edit")
        for widget in (self.btn_edit, self.btn_save_type, self.btn_new_type, self.btn_save_resp):
            widget.setVisible(can_edit)
        self.type_combo.setEnabled(can_edit)
        self.resp_combo.setEnabled(can_edit)
        self.btn_change_status.setVisible(self.allowed("status"))

        self.load_metadata_and_asset()

    def load_metadata_and_asset(self):
        """Betölti a legördülőkhöz szükséges listákat a háttérben."""
        w_types = Worker(self.api.get_asset_types, self.token)
        w_types.signals.finished.connect(self.on_types_loaded)
        w_types.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(w_types)

        w_persons = Worker(self.api.get_persons, self.token)
        w_persons.signals.finished.connect(self.on_persons_loaded)
        w_persons.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(w_persons)

    def load_asset_details(self):
        # Eszköz részletek lekérése
        worker = Worker(self.api.get_asset, self.token, self.asset_id)
        worker.signals.finished.connect(self.on_loaded)
        worker.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(worker)

        # Eszköz előzmények lekérése
        h_worker = Worker(self.api.get_asset_history, self.token, self.asset_id)
        h_worker.signals.finished.connect(self.on_history_loaded)
        h_worker.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(h_worker)

    def _fill_types(self, types):
        self.type_combo.clear()
        for t in types:
            self.type_combo.addItem(t.name, t.id)

    def on_types_loaded(self, types):
        self._fill_types(types)
        # Ha a típusok megvannak, betöltjük az eszközt is
        self.load_asset_details()

    def on_persons_loaded(self, persons):
        self.resp_combo.clear()
        self.resp_combo.addItem("— nincs —", None)
        # Szövegként tároljuk: a QComboBox.findData a UUID-ot nem egyenlőség, hanem azonosság
        # szerint keresné, és a szerver válaszából mindig új objektum jön.
        for p in persons:
            self.resp_combo.addItem(p.name, str(p.id))
        self._select_current()

    def _select_current(self):
        """A legördülőkben a jelenlegi típus és felelős.

        A személyek és az adatlap két külön kérés, bármelyik érkezhet előbb; ezért mindkét
        válasz után lefut, és csak azt állítja, amihez már minden adat megvan.
        """
        detail = self.current_detail
        if detail is None:
            return
        if detail.asset_type_id is not None:
            idx = self.type_combo.findData(detail.asset_type_id)
            if idx >= 0:
                self.type_combo.setCurrentIndex(idx)
        if self.resp_combo.count():
            person_id = str(detail.responsible.id) if detail.responsible is not None else None
            idx = self.resp_combo.findData(person_id) if person_id else 0
            self.resp_combo.setCurrentIndex(max(idx, 0))

    def on_loaded(self, detail):
        self.current_detail = detail
        self.info_label.setText(
            f"Név: {detail.name}\n"
            f"Eszközszám: {detail.asset_number}/{detail.sub_number}\n"
            f"Körzet: {detail.zone_code} | Mennyiség: {detail.quantity}\n"
            f"Gyári szám: {detail.serial_number or '-'}\n"
            f"Aktiválva: {detail.activated_on or '-'}"
        )

        self.lbl_status.setText(STATUS_LABELS[detail.status])
        self.lbl_room.setText(detail.room or "még nem olvasták be")
        self._select_current()

        self.codes_table.setRowCount(len(detail.codes))
        for row, code in enumerate(detail.codes):
            self.codes_table.setItem(row, 0, QTableWidgetItem(code.code))
            self.codes_table.setItem(row, 1, QTableWidgetItem(code.code_type))
            self.codes_table.setItem(row, 2, QTableWidgetItem("igen" if code.is_primary else ""))

        self.loaded_accessories = detail.accessories
        self.accessories_list.clear()
        if not self.loaded_accessories:
            self.accessories_list.addItem("Nincs tartozéka.")
        for acc in self.loaded_accessories:
            self.accessories_list.addItem(f"{acc.asset_number}/{acc.sub_number} – {acc.name}")

    def on_history_loaded(self, history_entries):
        self.history_list.clear()
        if not history_entries:
            self.history_list.addItem("Nincs előzmény.")
            return
        for entry in history_entries:
            time_str = entry.at.astimezone().strftime("%Y.%m.%d. %H:%M")
            by_str = f" ({entry.by})" if entry.by else ""
            line = f"{time_str} · {entry.text}{by_str}"
            self.history_list.addItem(line)

    def allowed(self, permission):
        return self.role is None or can(self.role, permission)

    def open_edit_dialog(self):
        dialog = AssetEditDialog(self.api, self.token, self.asset_id, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.saved = True
            self.load_asset_details()

    def open_status_dialog(self):
        # Dani ablaka: kötelező indoklás, és a mentés alatt nem zárható be
        current = self.current_detail.status if self.current_detail is not None else "ACTIVE"
        dialog = StatusDialog(self.api, self.token, self.asset_id, current, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.saved = True
            self.load_asset_details()

    def save_asset_type(self):
        selected_type_id = self.type_combo.currentData()
        if selected_type_id is None:
            return
        worker = Worker(self.api.set_asset_type, self.token, self.asset_id, selected_type_id)
        worker.signals.finished.connect(self.on_type_saved)
        worker.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(worker)

    def on_type_saved(self, updated_detail):
        # Az adatlap nyitva marad, hogy ugyanott a felelőst is be lehessen állítani.
        self.saved = True
        self.on_loaded(updated_detail)
        QMessageBox.information(self, "Siker", "A típus sikeresen mentve.")

    def create_new_type(self):
        text, ok = QInputDialog.getText(self, "Új típus felvétele", "Add meg az új típust:")
        if ok and text.strip():
            worker = Worker(self.api.create_asset_type, self.token, text.strip())
            worker.signals.finished.connect(self.on_new_type_created)
            worker.signals.error.connect(self.on_error)
            QThreadPool.globalInstance().start(worker)

    def on_new_type_created(self, new_type):
        # Kötött metódus kell, nem beágyazott függvény: csak így fut a válasz a felületi szálon.
        self.pending_type_id = new_type.id
        worker = Worker(self.api.get_asset_types, self.token)
        worker.signals.finished.connect(self.on_types_reloaded)
        worker.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(worker)

    def on_types_reloaded(self, types):
        self._fill_types(types)
        idx = self.type_combo.findData(self.pending_type_id)
        self.pending_type_id = None
        if idx >= 0:
            self.type_combo.setCurrentIndex(idx)
            self.save_asset_type()

    def save_responsible(self):
        selected_person_id = self.resp_combo.currentData()
        if selected_person_id is None:
            QMessageBox.warning(self, "Figyelmeztetés", "Kérlek válassz ki egy felelőst!")
            return
        worker = Worker(
            self.api.set_responsible, self.token, self.asset_id, UUID(selected_person_id)
        )
        worker.signals.finished.connect(self.on_resp_saved)
        worker.signals.error.connect(self.on_error)
        QThreadPool.globalInstance().start(worker)

    def on_resp_saved(self, updated_detail):
        self.saved = True
        self.on_loaded(updated_detail)
        QMessageBox.information(self, "Siker", "A felelős sikeresen mentve.")

    def on_error(self, err_msg):
        self.info_label.setText("Hiba történt a művelet során.")
        QMessageBox.critical(self, "Hiba", err_msg)

    def on_accessory_double_clicked(self, item):
        row = self.accessories_list.row(item)
        if row < len(self.loaded_accessories):
            acc_id = self.loaded_accessories[row].id
            AssetDetailDialog(self.api, self.token, acc_id, self.parent(), self.role).exec()
