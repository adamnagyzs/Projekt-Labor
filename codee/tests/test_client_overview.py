# A pytest-qt qtbot metódusai tipizálatlanok; a kliens többi részéhez hasonlóan itt sem strict.
# pyright: reportUnknownMemberType=false

from datetime import UTC, datetime
from uuid import UUID, uuid4

from leltariv_client.pages.overview import NO_PERIOD_TEXT, OverviewPage
from leltariv_contracts.inventory import (
    ComparisonSummary,
    PeriodOut,
    PeriodOverview,
    ZoneOverview,
)
from PySide6.QtWidgets import QProgressBar
from pytestqt.qtbot import QtBot


def make_summary(progress: float, found: int, missing: int) -> ComparisonSummary:
    return ComparisonSummary(
        expected_assets=found + missing,
        found=found,
        inherited=0,
        partial=0,
        missing=missing,
        surplus=0,
        foreign=0,
        unknown=0,
        progress_percent=progress,
    )


class FakeOverviewApi:
    def __init__(
        self,
        periods: list[PeriodOut],
        overview: PeriodOverview | None = None,
        error: str | None = None,
    ) -> None:
        self.periods = periods
        self.overview = overview
        self.error = error

    def get_periods(self, token: str) -> list[PeriodOut]:
        if self.error:
            raise ValueError(self.error)
        return list(self.periods)

    def get_overview(self, token: str, period_id: UUID) -> PeriodOverview:
        assert self.overview is not None
        return self.overview


def test_overview_renders_two_zones_with_progress_bars(qtbot: QtBot) -> None:
    period = PeriodOut(
        id=uuid4(),
        name="2026. évi leltár",
        year=2026,
        state="ACTIVE",
        opened_at=datetime(2026, 11, 1, 8, 0, tzinfo=UTC),
    )
    overview = PeriodOverview(
        period=period,
        zones=[
            ZoneOverview(
                zone_code="261",
                summary=make_summary(73.4, found=73, missing=27),
                last_scan_at=datetime(2026, 12, 1, 10, 30, tzinfo=UTC),
            ),
            ZoneOverview(
                zone_code="262",
                summary=make_summary(0.0, found=0, missing=50),
                last_scan_at=None,
            ),
        ],
    )
    page = OverviewPage(FakeOverviewApi([period], overview), "token")
    qtbot.addWidget(page)
    page.show()

    qtbot.waitUntil(lambda: page.table.rowCount() == 2)
    assert page.title_label.text() == "2026. évi leltár · aktív"
    assert page.body.currentWidget() is page.table
    item0 = page.table.item(0, 0)
    item1 = page.table.item(1, 0)
    item1_scan = page.table.item(1, 7)
    assert item0 is not None and item0.text() == "261"
    assert item1 is not None and item1.text() == "262"
    assert item1_scan is not None and item1_scan.text() == "—"

    bar0 = page.table.cellWidget(0, 1)
    bar1 = page.table.cellWidget(1, 1)
    assert isinstance(bar0, QProgressBar)
    assert isinstance(bar1, QProgressBar)
    assert bar0.value() == 73
    assert bar0.text() == "73%"
    assert bar1.value() == 0
    assert bar1.text() == "0%"


def test_overview_shows_empty_message_without_periods(qtbot: QtBot) -> None:
    page = OverviewPage(FakeOverviewApi([]), "token")
    qtbot.addWidget(page)
    page.show()

    qtbot.waitUntil(lambda: page.body.currentWidget() is page.empty_label)
    assert page.empty_label.text() == NO_PERIOD_TEXT
    assert page.refresh_button.isEnabled()


def test_overview_shows_error_message_verbatim(qtbot: QtBot) -> None:
    message = "A szerver nem érhető el (http://127.0.0.1:8000). Fut a szerver?"
    page = OverviewPage(FakeOverviewApi([], error=message), "token")
    qtbot.addWidget(page)
    page.show()

    qtbot.waitUntil(lambda: page.error_label.isVisible())
    assert page.error_label.text() == message
    assert page.refresh_button.isEnabled()
