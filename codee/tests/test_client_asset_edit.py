# pyright: reportUnknownMemberType=false

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from leltariv_client.asset_edit_dialog import BAD_INPUT, AssetEditDialog
from leltariv_client.dialogs import AssetDetailDialog
from leltariv_client.pages.users import UsersPanel
from leltariv_contracts.assets import AssetCreate, AssetDetail, AssetTypeOut, AssetUpdate
from leltariv_contracts.auth import UserCreate, UserOut, UserUpdate
from leltariv_contracts.zones import ZoneOut
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from tests.test_client_assets import ASSET_ID, FakeApi


class EditApi(FakeApi):
    def __init__(self, error: str | None = None) -> None:
        super().__init__()
        self.error = error
        self.created: list[AssetCreate] = []
        self.updated: list[tuple[UUID, AssetUpdate]] = []

    def get_zones(self, token: str) -> list[ZoneOut]:
        return [ZoneOut(id=1, code="261", name="A"), ZoneOut(id=2, code="262", name="B")]

    def get_asset_types(self, token: str) -> list[AssetTypeOut]:
        return [AssetTypeOut(id=1, name="Bútor")]

    def create_asset(self, token: str, request: AssetCreate) -> AssetDetail:
        if self.error:
            raise ValueError(self.error)
        self.created.append(request)
        return self.get_asset(token, uuid4())

    def update_asset(self, token: str, asset_id: UUID, request: AssetUpdate) -> AssetDetail:
        self.updated.append((asset_id, request))
        return self.get_asset(token, asset_id)


def test_new_asset(qtbot: QtBot) -> None:
    api = EditApi()
    dialog = AssetEditDialog(api, "token", None)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.zone_combo.count() == 2 and dialog.type_combo.count() == 2)
    assert not dialog.save_button.isEnabled()

    dialog.asset_number_input.setText("88880001")
    dialog.name_input.setText("Kézi szék")
    dialog.zone_combo.setCurrentIndex(1)
    dialog.type_combo.setCurrentIndex(1)
    dialog.quantity_input.setValue(4)
    dialog.activated_input.setText("2026-13-01")
    dialog.save_button.click()
    assert dialog.error_label.text() == BAD_INPUT
    assert not api.created

    dialog.activated_input.setText("2026-03-01")
    dialog.value_input.setText("15 000,50")
    with qtbot.waitSignal(dialog.accepted):
        dialog.save_button.click()
    request = api.created[0]
    assert (request.asset_number, request.zone_code, request.asset_type_id) == (
        "88880001",
        "262",
        1,
    )
    assert (request.quantity, request.activated_on) == (4, date(2026, 3, 1))
    assert request.gross_value == Decimal("15000.50")
    assert dialog.result_detail is not None


def test_server_error_keeps_dialog_open(qtbot: QtBot) -> None:
    dialog = AssetEditDialog(EditApi(error="Ez az eszközszám már szerepel."), "token", None)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.zone_combo.count() == 2)
    dialog.asset_number_input.setText("1")
    dialog.name_input.setText("Szék")
    dialog.save_button.click()
    qtbot.waitUntil(lambda: dialog.error_label.text() == "Ez az eszközszám már szerepel.")
    assert dialog.isVisible() and dialog.save_button.isEnabled()
    assert dialog.name_input.text() == "Szék"


def test_edit_asset(qtbot: QtBot) -> None:
    api = EditApi()
    dialog = AssetEditDialog(api, "token", ASSET_ID)
    qtbot.addWidget(dialog)
    qtbot.waitUntil(lambda: dialog.name_input.text() == "Szék")
    assert not dialog.asset_number_input.isEnabled() and not dialog.zone_combo.isEnabled()

    dialog.quantity_input.setValue(3)
    with qtbot.waitSignal(dialog.accepted):
        dialog.save_button.click()
    asset_id, request = api.updated[0]
    assert (asset_id, request.name, request.quantity) == (ASSET_ID, "Szék", 3)


@pytest.mark.parametrize(
    ("role", "can_edit"), [("ADMIN", True), ("LELTAROZO", False), ("OLVASO", False)]
)
def test_detail_dialog_follows_role(qtbot: QtBot, role: str, can_edit: bool) -> None:
    dialog = AssetDetailDialog(FakeApi(), "token", ASSET_ID, role=role)
    qtbot.addWidget(dialog)
    assert dialog.btn_edit.isHidden() is not can_edit
    assert dialog.btn_save_type.isHidden() is not can_edit
    assert dialog.btn_change_status.isHidden() is (role == "OLVASO")


class UsersApi:
    def __init__(self) -> None:
        self.users = [
            UserOut(
                id=uuid4(), email="admin@x.hu", display_name="Admin", role="ADMIN", is_active=True
            )
        ]
        self.updates: list[UserUpdate] = []

    def get_users(self, token: str) -> list[UserOut]:
        return list(self.users)

    def create_user(self, token: str, request: UserCreate) -> UserOut:
        raise AssertionError

    def update_user(self, token: str, user_id: UUID, request: UserUpdate) -> UserOut:
        self.updates.append(request)
        if request.is_active is False:
            raise ValueError("Saját magadat nem tilthatod le.")
        return self.users[0]


def test_users_panel(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    api = UsersApi()
    panel = UsersPanel(api, "token")
    qtbot.addWidget(panel)
    qtbot.waitUntil(lambda: panel.table.rowCount() == 1)
    cells = [panel.table.item(0, c) for c in range(4)]
    assert [cell.text() if cell else None for cell in cells] == [
        "Admin",
        "admin@x.hu",
        "Rendszergazda",
        "igen",
    ]
    assert not panel.active_button.isEnabled()

    panel.table.selectRow(0)
    assert panel.active_button.text() == "Letiltás"

    def yes(*_args: object) -> QMessageBox.StandardButton:
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", yes)
    panel.active_button.click()
    qtbot.waitUntil(lambda: panel.error_label.text() == "Saját magadat nem tilthatod le.")
    assert api.updates == [UserUpdate(is_active=False)]
