import asyncio
import json

import httpx
from fastapi import Request
from leltariv_client.errors import UNEXPECTED, UNREACHABLE, SessionExpiredError, user_message
from leltariv_client.worker import Worker, session_signals
from leltariv_server.main import UNEXPECTED_DETAIL, unexpected_error
from pytestqt.qtbot import QtBot


def test_user_message() -> None:
    assert user_message(httpx.ConnectError("refused")) == UNREACHABLE
    try:
        try:
            raise httpx.ConnectError("refused")
        except httpx.RequestError as error:
            raise ValueError("A szerver nem érhető el (http://x). Fut a szerver?") from error
    except ValueError as wrapped:
        assert user_message(wrapped) == UNREACHABLE
    assert (
        user_message(ValueError("Ez az e-mail-cím már foglalt.")) == "Ez az e-mail-cím már foglalt."
    )
    assert user_message(RuntimeError()) == UNEXPECTED
    assert "lejárt" in user_message(SessionExpiredError())


def test_worker_reports_expired_session(qtbot: QtBot) -> None:
    def expired() -> None:
        raise SessionExpiredError

    worker = Worker(expired)
    messages: list[str] = []
    worker.signals.error.connect(messages.append)
    with qtbot.waitSignal(session_signals.expired, timeout=1000):
        worker.run()
    assert messages == [user_message(SessionExpiredError())]


def test_unexpected_server_error_hides_details() -> None:
    response = asyncio.run(unexpected_error(Request({"type": "http"}), RuntimeError("belső titok")))
    assert response.status_code == 500
    assert json.loads(bytes(response.body)) == {"detail": UNEXPECTED_DETAIL}
