# A pytest-qt qtbot metódusai tipizálatlanok; a kliens többi részéhez hasonlóan itt sem strict.
# pyright: reportUnknownMemberType=false

import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from leltariv_client.app import MainWindow
from leltariv_client.dialogs import AssetDetailDialog
from leltariv_contracts.assets import (
    AssetDetail,
    AssetListItem,
    AssetPage,
    AssetTypeOut,
    HistoryEntry,
    PersonOut,
)
from leltariv_contracts.filters import AssetFilter
from leltariv_contracts.inventory import (
    ComparisonOut,
    ComparisonSummary,
    PeriodOut,
    PeriodOverview,
    SessionOut,
    ZoneOverview,
)
from leltariv_contracts.rooms import RoomOut
from leltariv_contracts.zones import ZoneOut
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

ASSET_ID = uuid4()
PERIOD_ID = uuid4()
ANNA = PersonOut(id=uuid4(), name="Teszt Anna")
BELA = PersonOut(id=uuid4(), name="Teszt Béla")


class FakeApi:
    """Álkliens az eszközlistához és az adatlaphoz; a személyek válaszát vissza is tudja tartani."""

    def __init__(self) -> None:
        self.types = [AssetTypeOut(id=1, name="Bútor"), AssetTypeOut(id=2, name="Egyéb")]
        self.responsible: PersonOut | None = ANNA
        self.asset_type_id = 1
        self.persons_release = threading.Event()
        self.persons_release.set()
        self.saved_types: list[int] = []
        self.saved_persons: list[UUID] = []

    def get_zones(self, token: str) -> list[ZoneOut]:
        return [ZoneOut(id=1, code="262", name="B")]

    def get_rooms(self, token: str, zone_code: str) -> list[RoomOut]:
        return []

    def get_asset_types(self, token: str) -> list[AssetTypeOut]:
        return list(self.types)

    def create_asset_type(self, token: str, name: str) -> AssetTypeOut:
        new = AssetTypeOut(id=len(self.types) + 1, name=name)
        self.types.append(new)
        return new

    def get_periods(self, token: str) -> list[PeriodOut]:
        return [
            PeriodOut(
                id=PERIOD_ID,
                name="2026. évi leltár",
                year=2026,
                state="ACTIVE",
                opened_at=datetime(2026, 11, 1, 8, 0, tzinfo=UTC),
            )
        ]

    def get_overview(self, token: str, period_id: UUID) -> PeriodOverview:
        period = self.get_periods(token)[0]
        summary = ComparisonSummary(
            expected_assets=1,
            found=1,
            inherited=0,
            partial=0,
            missing=0,
            surplus=0,
            foreign=0,
            unknown=0,
            progress_percent=100.0,
        )
        return PeriodOverview(
            period=period,
            zones=[ZoneOverview(zone_code="262", summary=summary, last_scan_at=None)],
        )

    def get_comparison(self, token: str, period_id: UUID, zone_code: str) -> ComparisonOut:
        period = self.get_periods(token)[0]
        summary = ComparisonSummary(
            expected_assets=1,
            found=1,
            inherited=0,
            partial=0,
            missing=0,
            surplus=0,
            foreign=0,
            unknown=0,
            progress_percent=100.0,
        )
        return ComparisonOut(
            period=period, zone_code=zone_code, summary=summary, rows=[], foreign=[], unknown=[]
        )

    def get_snapshots(self, token: str) -> list[object]:
        return []

    def get_snapshot_db(self, token: str) -> None:
        return None

    def get_users(self, token: str) -> list[object]:
        return []

    def get_persons(self, token: str) -> list[PersonOut]:
        self.persons_release.wait(timeout=5)
        # mindig új objektumok, ahogy a szerver válaszából
        return [PersonOut.model_validate(p.model_dump()) for p in (ANNA, BELA)]

    def get_assets(self, *args: object, **kwargs: object) -> AssetPage:
        item = AssetListItem(
            id=ASSET_ID, asset_number="1", sub_number=0, name="Szék", zone_code="262"
        )
        return AssetPage(items=[item], total=1, page=1, page_size=50)

    def get_asset(self, token: str, asset_id: UUID) -> AssetDetail:
        type_name = next(t.name for t in self.types if t.id == self.asset_type_id)
        responsible = (
            PersonOut.model_validate(self.responsible.model_dump()) if self.responsible else None
        )
        return AssetDetail(
            id=asset_id,
            asset_number="1",
            sub_number=0,
            name="Szék",
            zone_code="262",
            quantity=1,
            asset_type=type_name,
            asset_type_id=self.asset_type_id,
            responsible=responsible,
            codes=[],
            accessories=[],
        )

    def set_asset_type(self, token: str, asset_id: UUID, asset_type_id: int) -> AssetDetail:
        self.saved_types.append(asset_type_id)
        self.asset_type_id = asset_type_id
        return self.get_asset(token, asset_id)

    def set_responsible(self, token: str, asset_id: UUID, person_id: UUID) -> AssetDetail:
        self.saved_persons.append(person_id)
        self.responsible = next(p for p in (ANNA, BELA) if p.id == person_id)
        return self.get_asset(token, asset_id)

    def start_session(self, token: str, zone_code: str) -> SessionOut:
        return SessionOut(
            id=uuid4(), zone_code=zone_code, period_name="2026", started_at=datetime.now(UTC)
        )

    def get_asset_history(self, token: str, asset_id: UUID) -> list[HistoryEntry]:
        return [HistoryEntry(at=datetime.now(UTC), kind="CREATED", text="Felvéve.")]


@pytest.fixture(autouse=True)
def no_message_boxes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    shown: list[str] = []

    def record(*args: object, **_kwargs: object) -> None:
        shown.append(str(args[2]))

    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, record)
    return shown


def open_dialog(qtbot: QtBot, api: FakeApi) -> AssetDetailDialog:
    dialog = AssetDetailDialog(api, "token", ASSET_ID)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_list_loads_after_login_without_touching_filters(qtbot: QtBot) -> None:
    window = MainWindow(FakeApi(), "token", "Teszt", "ADMIN")
    qtbot.addWidget(window)

    qtbot.waitUntil(lambda: window.model.rowCount() == 1)


def test_detail_shows_current_responsible_even_if_persons_arrive_late(qtbot: QtBot) -> None:
    api = FakeApi()
    api.persons_release.clear()  # az adatlap előbb ér vissza, mint a személyek
    dialog = open_dialog(qtbot, api)
    qtbot.waitUntil(lambda: dialog.current_detail is not None)

    api.persons_release.set()
    qtbot.waitUntil(lambda: dialog.resp_combo.count() == 3)
    assert dialog.resp_combo.currentText() == "Teszt Anna"
    assert dialog.type_combo.currentText() == "Bútor"


def test_saving_responsible_keeps_dialog_open(qtbot: QtBot) -> None:
    api = FakeApi()
    dialog = open_dialog(qtbot, api)
    qtbot.waitUntil(lambda: dialog.resp_combo.currentText() == "Teszt Anna")

    dialog.resp_combo.setCurrentIndex(dialog.resp_combo.findText("Teszt Béla"))
    dialog.save_responsible()

    qtbot.waitUntil(lambda: api.saved_persons == [BELA.id])
    qtbot.waitUntil(lambda: dialog.saved)
    assert dialog.isVisible()
    assert dialog.resp_combo.currentText() == "Teszt Béla"


def test_new_type_is_selected_and_saved(qtbot: QtBot) -> None:
    api = FakeApi()
    dialog = open_dialog(qtbot, api)
    qtbot.waitUntil(lambda: dialog.current_detail is not None)

    new_type = api.create_asset_type("token", "Laborpad")
    dialog.on_new_type_created(new_type)

    qtbot.waitUntil(lambda: api.saved_types == [new_type.id])
    qtbot.waitUntil(lambda: dialog.type_combo.currentText() == "Laborpad")


def test_advanced_filters_and_clear(qtbot: QtBot, tmp_path: Path) -> None:
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    window = MainWindow(FakeApi(), "token", "Teszt", "ADMIN")
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.zone_combo.count() == 2 and window.period_combo.count() == 2)

    # Üres panelnél csak az alapérték (Aktív) van a szűrőben, az eredményválasztó tiltott.
    assert window.current_filter() == AssetFilter(status="ACTIVE")
    assert not window.period_result_combo.isEnabled()
    assert window.advanced_toggle.text() == "Részletes szűrés"

    # Értékhatár + felelős nélküliek -> a szűrőben ott van, a gomb felirata „(2)”.
    window.value_min_input.setText("1000000")
    window.value_min_input.editingFinished.emit()
    window.no_responsible_cb.setChecked(True)
    f = window.current_filter()
    assert f.value_min == Decimal("1000000")
    assert f.no_responsible is True
    assert window.advanced_toggle.text() == "Részletes szűrés (2)"

    # Körzet választásával a leltári eredmény engedélyezett lesz.
    window.zone_combo.setCurrentText("262")
    assert window.period_combo.isEnabled()
    assert window.period_result_combo.isEnabled()
    window.period_combo.setCurrentIndex(1)
    window.period_result_combo.setCurrentIndex(window.period_result_combo.findData("MISSING"))
    window.no_responsible_cb.setChecked(False)
    f2 = window.current_filter()
    assert f2.zone == "262"
    assert f2.period_id == PERIOD_ID
    assert f2.period_result == "MISSING"
    assert window.advanced_toggle.text() == "Részletes szűrés (2)"

    # Szűrők törlése: minden visszatér az alapértékre.
    window.clear_filters()
    assert window.current_filter() == AssetFilter(status="ACTIVE")
    assert not window.period_result_combo.isEnabled()
    assert window.advanced_toggle.text() == "Részletes szűrés"


def test_hidden_columns_persisted_across_windows(qtbot: QtBot, tmp_path: Path) -> None:
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))

    first = MainWindow(FakeApi(), "token", "Teszt", "ADMIN")
    qtbot.addWidget(first)
    # Alapból a „Gyári szám” és a „Bruttó érték” rejtett.
    serial_col = first.model.headers.index("Gyári szám")
    value_col = first.model.headers.index("Bruttó érték")
    type_col = first.model.headers.index("Típus")
    assert first.table.isColumnHidden(serial_col)
    assert first.table.isColumnHidden(value_col)
    assert not first.table.isColumnHidden(type_col)

    # Elrejtjük a Típus oszlopot és megmutatjuk a Bruttó értéket.
    first.set_column_hidden(type_col, True)
    first.set_column_hidden(value_col, False)

    second = MainWindow(FakeApi(), "token", "Teszt", "ADMIN")
    qtbot.addWidget(second)
    assert second.table.isColumnHidden(serial_col)
    assert second.table.isColumnHidden(type_col)
    assert not second.table.isColumnHidden(value_col)


def test_role_hides_unauthorized_nav_and_buttons(qtbot: QtBot, tmp_path: Path) -> None:
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))

    reader = MainWindow(FakeApi(), "token", "Olga", "OLVASO")
    qtbot.addWidget(reader)
    assert reader.stack.currentIndex() == 0
    assert "Olvasó" in reader.header_label.text()
    assert reader.nav_list.item(2).isHidden()  # Leltározás
    assert reader.nav_list.item(6).isHidden()  # Adminisztráció
    assert reader.new_asset_button.isHidden()
    assert reader.print_labels_button.isHidden()
    assert not reader.export_button.isHidden()

    admin = MainWindow(FakeApi(), "token", "Elek", "ADMIN")
    qtbot.addWidget(admin)
    assert "Rendszergazda" in admin.header_label.text()
    assert not admin.nav_list.item(2).isHidden()
    assert not admin.nav_list.item(6).isHidden()
    assert not admin.new_asset_button.isHidden()
    assert not admin.print_labels_button.isHidden()
    assert not admin.print_labels_button.isEnabled()
