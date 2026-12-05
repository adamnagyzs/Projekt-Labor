from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from leltariv_contracts.filters import AssetFilter
from PySide6.QtWidgets import QWidget


def save_download(
    parent: QWidget,
    title: str,
    suggested_name: str,
    name_filter: str,
    fetch: Callable[[Path], None],
) -> None:
    raise NotImplementedError("A letöltés a 11–12. alkalomban készül.")


def save_asset_export(parent: QWidget, api, token: str, filters: AssetFilter) -> None:
    raise NotImplementedError("Az eszközlista exportja a 11–12. alkalomban készül.")


def print_labels(parent: QWidget, api, token: str, asset_ids: list[UUID]) -> None:
    raise NotImplementedError("A címkenyomtatás a 11–12. alkalomban készül.")
