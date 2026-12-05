# A pytest-qt qtbot metódusai tipizálatlanok; a kliens többi részéhez hasonlóan itt sem strict.
# pyright: reportUnknownMemberType=false

from datetime import UTC, datetime
from uuid import UUID, uuid4

from leltariv_client.pages.reports import NO_PERIOD, ReportsPage
from leltariv_contracts.inventory import (
    ComparisonSummary,
    PeriodOut,
    PeriodOverview,
    PeriodState,
    ZoneOverview,
)
from pytestqt.qtbot import QtBot


def _period(name: str, state: PeriodState) -> PeriodOut:
    return PeriodOut(id=uuid4(), name=name, year=2026, state=state, opened_at=datetime.now(UTC))


def _zone(code: str, expected: int, found: int, progress: float) -> ZoneOverview:
    return ZoneOverview(
        zone_code=code,
        summary=ComparisonSummary(
            expected_assets=expected,
            found=found,
            inherited=0,
            partial=1,
            missing=expected - found - 1,
            surplus=2,
            foreign=0,
            unknown=0,
            progress_percent=progress,
        ),
    )


class FakeApi:
    """Egy lezárt és egy aktív időszak; az áttekintésben két körzet."""

    def __init__(
        self,
        periods: list[PeriodOut] | None = None,
        error: str | None = None,
    ) -> None:
        self.periods = (
            [_period("2025. évi leltár", "CLOSED"), _period("2026. évi leltár", "ACTIVE")]
            if periods is None
            else periods
        )
        self.error = error
        self.requested: list[UUID] = []

    def get_periods(self, token: str) -> list[PeriodOut]:
        return self.periods

    def get_overview(self, token: str, period_id: UUID) -> PeriodOverview:
        self.requested.append(period_id)
        if self.error is not None:
            raise ValueError(self.error)
        period = next(p for p in self.periods if p.id == period_id)
        return PeriodOverview(
            period=period,
            zones=[_zone("261", 1089, 31, 2.8), _zone("262", 2531, 2100, 87.46)],
        )


def _page(qtbot: QtBot, api: FakeApi) -> ReportsPage:
    page = ReportsPage(api, "test-token", "OLVASO")
    qtbot.addWidget(page)
    return page


def test_one_row_per_zone_of_the_active_period(qtbot: QtBot) -> None:
    api = FakeApi()
    page = _page(qtbot, api)
    qtbot.waitUntil(lambda: page.table.rowCount() == 2)

    assert api.requested == [api.periods[1].id]  # az aktív időszak van kiválasztva
    texts = [page.table.item(1, column).text() for column in range(7)]  # type: ignore[union-attr]
    assert texts == ["262", "2531", "2100", "430", "1", "2", "87,5%"]


def test_buttons_need_a_selected_zone(qtbot: QtBot) -> None:
    page = _page(qtbot, FakeApi())
    qtbot.waitUntil(lambda: page.table.rowCount() == 2)

    assert not page.report_button.isEnabled()
    assert not page.export_button.isEnabled()
    page.table.selectRow(1)
    assert page.selected_zone() == "262"
    assert page.report_button.isEnabled()
    assert page.export_button.isEnabled()


def test_api_error_is_shown_verbatim(qtbot: QtBot) -> None:
    page = _page(qtbot, FakeApi(error="A szerver nem érhető el, fut az indító?"))
    qtbot.waitUntil(lambda: page.error_label.text() != "")

    assert page.error_label.text() == "A szerver nem érhető el, fut az indító?"
    assert not page.error_label.isHidden()
    assert page.table.rowCount() == 0


def test_without_periods_the_sentence_replaces_the_table(qtbot: QtBot) -> None:
    page = _page(qtbot, FakeApi(periods=[]))
    qtbot.waitUntil(lambda: page.stack.currentWidget() is page.empty_label)

    assert page.empty_label.text() == NO_PERIOD
    assert not page.report_button.isEnabled()
