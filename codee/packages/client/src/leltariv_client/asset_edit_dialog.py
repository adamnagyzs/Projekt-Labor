from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from leltariv_contracts.assets import AssetCreate, AssetDetail, AssetUpdate
from PySide6.QtCore import QRegularExpression, Qt, QThreadPool, Slot
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from leltariv_client.worker import Worker

BAD_INPUT = "Az aktiválás ÉÉÉÉ-HH-NN alakú dátum, a bruttó érték nem negatív szám legyen."


class AssetEditDialog(QDialog):
    def __init__(self, api, token: str, asset_id: UUID | None, parent: QWidget | None = None):
        super().__init__(parent)
        self.api = api
        self.token = token
        self.asset_id = asset_id
        self.result_detail: AssetDetail | None = None
        self._loading = asset_id is not None
        self._saving = False

        self.setWindowTitle("Új eszköz" if asset_id is None else "Eszköz szerkesztése")
        self.resize(460, 0)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        self.asset_number_input = QLineEdit()
        self.asset_number_input.setMaxLength(20)
        self.asset_number_input.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"\d*"), self)
        )
        self.sub_number_input = QSpinBox()
        self.sub_number_input.setRange(0, 9999)
        self.name_input = QLineEdit()
        self.name_input.setMaxLength(200)
        self.zone_combo = QComboBox()
        self.quantity_input = QSpinBox()
        self.quantity_input.setRange(1, 100000)
        self.inventory_input = QLineEdit()
        self.inventory_input.setMaxLength(30)
        self.serial_input = QLineEdit()
        self.serial_input.setMaxLength(100)
        self.type_combo = QComboBox()
        self.type_combo.addItem("nincs megadva", None)
        self.activated_input = QLineEdit()
        self.activated_input.setPlaceholderText("ÉÉÉÉ-HH-NN")
        self.value_input = QLineEdit()
        self.value_input.setPlaceholderText("Ft")

        form.addRow("Eszközszám *", self.asset_number_input)
        form.addRow("Alszám", self.sub_number_input)
        form.addRow("Megnevezés *", self.name_input)
        form.addRow("Körzet *", self.zone_combo)
        form.addRow("Darab", self.quantity_input)
        form.addRow("Leltárszám", self.inventory_input)
        form.addRow("Gyári szám", self.serial_input)
        form.addRow("Típus", self.type_combo)
        form.addRow("Aktiválás", self.activated_input)
        form.addRow("Bruttó érték", self.value_input)

        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #b00020;")
        layout.addWidget(self.error_label)

        self.save_button = QPushButton("Mentés")
        self.save_button.setDefault(True)
        self.cancel_button = QPushButton("Mégse")
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

        self.asset_number_input.textChanged.connect(self._update_save)
        self.name_input.textChanged.connect(self._update_save)
        self.zone_combo.currentIndexChanged.connect(self._update_save)
        self.save_button.clicked.connect(self._save)
        self.cancel_button.clicked.connect(self.reject)

        if asset_id is None:
            self._run(self.api.get_zones, self._on_zones)
            self._run(self.api.get_asset_types, self._on_types)
        else:
            for widget in (
                self.asset_number_input,
                self.sub_number_input,
                self.zone_combo,
                self.inventory_input,
                self.type_combo,
            ):
                widget.setEnabled(False)
            self._run(self.api.get_asset, self._on_loaded, asset_id)
        self._update_save()

    def _run(self, fn, on_finished, *args) -> None:
        worker = Worker(fn, self.token, *args)
        worker.signals.finished.connect(on_finished)
        worker.signals.error.connect(self._on_error)
        QThreadPool.globalInstance().start(worker)

    @Slot(object)
    def _on_zones(self, zones) -> None:
        for zone in zones:
            self.zone_combo.addItem(f"{zone.code} – {zone.name}", zone.code)

    @Slot(object)
    def _on_types(self, types) -> None:
        for asset_type in types:
            self.type_combo.addItem(asset_type.name, asset_type.id)

    @Slot(object)
    def _on_loaded(self, detail: AssetDetail) -> None:
        self.asset_number_input.setText(detail.asset_number)
        self.sub_number_input.setValue(detail.sub_number)
        self.name_input.setText(detail.name)
        self.zone_combo.addItem(detail.zone_code, detail.zone_code)
        self.quantity_input.setValue(detail.quantity)
        self.inventory_input.setText(detail.inventory_number or "")
        self.serial_input.setText(detail.serial_number or "")
        self.type_combo.setItemText(0, detail.asset_type or "nincs megadva")
        self.activated_input.setText(detail.activated_on.isoformat() if detail.activated_on else "")
        self.value_input.setText(str(detail.gross_value) if detail.gross_value is not None else "")
        self._loading = False
        self._update_save()

    def _request(self) -> AssetCreate | AssetUpdate:
        activated = self.activated_input.text().strip()
        value = self.value_input.text().strip().replace(" ", "").replace(",", ".")
        update = AssetUpdate(
            name=self.name_input.text().strip(),
            quantity=self.quantity_input.value(),
            serial_number=self.serial_input.text().strip() or None,
            activated_on=date.fromisoformat(activated) if activated else None,
            gross_value=Decimal(value) if value else None,
        )
        if self.asset_id is not None:
            return update
        return AssetCreate(
            asset_number=self.asset_number_input.text().strip(),
            sub_number=self.sub_number_input.value(),
            zone_code=self.zone_combo.currentData(),
            inventory_number=self.inventory_input.text().strip() or None,
            asset_type_id=self.type_combo.currentData(),
            **update.model_dump(),
        )

    @Slot()
    def _update_save(self) -> None:
        ready = bool(self.name_input.text().strip())
        if self.asset_id is None:
            ready = (
                ready
                and bool(self.asset_number_input.text().strip())
                and self.zone_combo.currentData() is not None
            )
        self.save_button.setEnabled(ready and not self._loading and not self._saving)

    def _set_saving(self, saving: bool) -> None:
        self._saving = saving
        self.cancel_button.setEnabled(not saving)
        self._update_save()

    @Slot()
    def _save(self) -> None:
        if not self.save_button.isEnabled():
            return
        try:
            request = self._request()
        except (ValueError, InvalidOperation):
            self.error_label.setText(BAD_INPUT)
            return
        self.error_label.clear()
        self._set_saving(True)
        if isinstance(request, AssetUpdate):
            self._run(self.api.update_asset, self._on_saved, self.asset_id, request)
        else:
            self._run(self.api.create_asset, self._on_saved, request)

    @Slot(object)
    def _on_saved(self, detail: AssetDetail) -> None:
        self.result_detail = detail
        self._set_saving(False)
        self.accept()

    @Slot(str)
    def _on_error(self, message: str) -> None:
        self.error_label.setText(message)
        self._loading = False
        self._set_saving(False)

    def reject(self) -> None:
        if not self._saving:
            super().reject()
