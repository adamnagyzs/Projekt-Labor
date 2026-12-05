"""A HTTP-kliens: mit küld el, és mit kezd a válasszal. Szerver helyett httpx.MockTransport."""

import json
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from leltariv_client.api import API_PREFIX, HttpApiClient
from leltariv_contracts.assets import AssetUpdate
from leltariv_contracts.filters import AssetFilter

BASE_URL = "http://szerver.test"


def make_client(handler: Callable[[httpx.Request], httpx.Response]) -> HttpApiClient:
    client = HttpApiClient(BASE_URL)
    # a feladat szerint a belső httpx-klienst cseréljük le, szerver helyett MockTransport
    transport = httpx.MockTransport(handler)
    client._client = httpx.Client(base_url=BASE_URL, transport=transport)  # pyright: ignore[reportPrivateUsage]
    return client


def detail_payload(asset_id: str) -> dict[str, object]:
    return {
        "id": asset_id,
        "asset_number": "3021345",
        "sub_number": 0,
        "name": "Oszcilloszkóp",
        "zone_code": "262",
        "quantity": 3,
        "codes": [],
        "accessories": [],
    }


def test_get_assets_sends_only_the_set_filters() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"items": [], "total": 0, "page": 2, "page_size": 50})

    client = make_client(handler)
    filters = AssetFilter(zone="262", status="ACTIVE", no_responsible=True)
    page = client.get_assets("tok", filters, 2, 50)

    assert page.page == 2
    request = seen[0]
    assert request.url.path == f"{API_PREFIX}/assets"
    assert dict(request.url.params) == {
        "zone": "262",
        "status": "ACTIVE",
        "no_responsible": "true",
        "page": "2",
        "page_size": "50",
    }
    assert request.headers["Authorization"] == "Bearer tok"


def test_update_asset_body_holds_only_the_given_field() -> None:
    asset_id = str(uuid4())
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=detail_payload(asset_id))

    client = make_client(handler)
    detail = client.update_asset("tok", uuid4(), AssetUpdate(quantity=3))

    assert detail.quantity == 3
    assert seen[0].method == "PATCH"
    assert json.loads(seen[0].content) == {"quantity": 3}


def test_download_report_writes_the_response_bytes(tmp_path: Path) -> None:
    period_id = uuid4()
    seen: list[httpx.Request] = []
    xlsx = b"PK\x03\x04 leltari riport"

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=xlsx)

    client = make_client(handler)
    target = tmp_path / "leltari-riport-2026-262.xlsx"
    client.download_report("tok", period_id, "262", target)

    assert target.read_bytes() == xlsx
    assert seen[0].url.path == f"{API_PREFIX}/periods/{period_id}/report.xlsx"
    assert dict(seen[0].url.params) == {"zone_code": "262"}


def test_error_response_detail_becomes_value_error(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "A megadott időszak nem található."})

    client = make_client(handler)

    with pytest.raises(ValueError, match="^A megadott időszak nem található.$"):
        client.get_overview("tok", uuid4())
    with pytest.raises(ValueError, match="^A megadott időszak nem található.$"):
        client.download_report("tok", uuid4(), "262", tmp_path / "x.xlsx")
    assert not (tmp_path / "x.xlsx").exists()
