"""Fájl letöltése a szerverről: mentési ablak, letöltés munkaszálon, majd megnyitás."""

from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from leltariv_contracts.filters import AssetFilter
from PySide6.QtCore import QObject, QThreadPool, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget
from shiboken6 import isValid

from leltariv_client.worker import Worker

#: A futó letöltések. A Worker a szálkészletben fut, és a futás közben semmi más nem
#: hivatkozik a jelzéseire meg a fogadójukra; e nélkül a Python eltakarítaná őket.
_running: set[object] = set()


class _Download(QObject):
    """Egy letöltés fogadója. QObject, hogy a munkaszál jelzései a felület szálán fussanak le."""

    def __init__(self, parent: QWidget, path: Path) -> None:
        super().__init__()
        self.parent_widget = parent
        self.path = path

    @Slot(object)
    def on_finished(self, _result: object) -> None:
        _running.discard(self)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.path)))

    @Slot(str)
    def on_error(self, message: str) -> None:
        _running.discard(self)
        # ha közben bezárták az ablakot, amiből indult, gazda nélkül jelenik meg
        parent = self.parent_widget if isValid(self.parent_widget) else None
        QMessageBox.warning(parent, "A letöltés nem sikerült", message)


def save_download(
    parent: QWidget,
    title: str,
    suggested_name: str,
    name_filter: str,
    fetch: Callable[[Path], None],
) -> None:
    """Fájlválasztó, a letöltés munkaszálon, siker után megnyitja a fájlt."""
    path, _selected = QFileDialog.getSaveFileName(parent, title, suggested_name, name_filter)
    if not path:
        return

    download = _Download(parent, Path(path))
    worker = Worker(fetch, download.path)
    worker.signals.finished.connect(download.on_finished)
    worker.signals.error.connect(download.on_error)
    _running.add(download)
    QThreadPool.globalInstance().start(worker)


def save_asset_export(parent: QWidget, api, token: str, filters: AssetFilter) -> None:
    save_download(
        parent,
        "Eszközlista mentése",
        "eszkozlista.xlsx",
        "Excel-munkafüzet (*.xlsx)",
        lambda path: api.export_assets(token, filters, path),
    )


def print_labels(parent: QWidget, api, token: str, asset_ids: list[UUID]) -> None:
    save_download(
        parent,
        "Címkék mentése",
        "cimkek.pdf",
        "PDF (*.pdf)",
        lambda path: api.print_labels(token, asset_ids, path),
    )
