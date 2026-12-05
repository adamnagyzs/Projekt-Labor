"""A pillanatkép-adatbázis és a csak olvasható mód.

A cím levezetése és a 409-es válasz adatbázis nélkül fut. A rögzítés valódi Postgrest kér:
csak a `TEST_DATABASE_URL` mellett fut (a CI-ban), és a végén eldobja a létrehozott
`_snapshot` adatbázist, az élőt pedig nem módosítja.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Generator
from types import SimpleNamespace

import pytest
from leltariv_infrastructure.db import snapshot_db
from leltariv_infrastructure.db.snapshot import dump
from leltariv_server.dependencies import READ_ONLY_DETAIL
from leltariv_server.main import database_error
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError, InternalError

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="TEST_DATABASE_URL nincs beállítva (csak a CI-ban fut)"
)


def test_snapshot_url_keeps_hosts_and_options(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SNAPSHOT_DATABASE_URL", raising=False)
    live = (
        "postgresql+psycopg://u:p@/leltariv"
        "?host=db:5432&host=db-replica:5432&target_session_attrs=read-write"
    )
    url = snapshot_db.snapshot_url(live)

    assert url.database == "leltariv_snapshot"
    assert url.query["host"] == ("db:5432", "db-replica:5432")
    assert url.query["target_session_attrs"] == "read-write"


def test_snapshot_url_can_be_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SNAPSHOT_DATABASE_URL", "postgresql+psycopg://u:p@h/masik")
    assert snapshot_db.snapshot_url("postgresql+psycopg://u:p@h/leltariv").database == "masik"


def test_viewer_prefers_standby_instead_of_read_write(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SNAPSHOT_DATABASE_URL", raising=False)
    live = (
        "postgresql+psycopg://u:p@/leltariv?host=a:5432&host=b:5432&target_session_attrs=read-write"
    )
    url = snapshot_db.viewer_url(live)

    assert url.database == "leltariv_snapshot"
    assert url.query["target_session_attrs"] == "prefer-standby"


def test_write_on_read_only_instance_is_a_clear_409() -> None:
    error = DBAPIError("INSERT ...", None, SimpleNamespace(sqlstate="25006"))  # type: ignore[arg-type]
    response = asyncio.run(database_error(None, error))  # type: ignore[arg-type]

    assert response.status_code == 409
    assert READ_ONLY_DETAIL.encode() in response.body


#: a psycopg pontos üzenete két hostnál, ha az adatbázis nem létezik; SQLSTATE nincs mellette
MISSING_DB_MESSAGE = (
    'connection failed: connection to server at "127.0.0.1", port 5433 failed: FATAL:  '
    'database "leltariv_snapshot" does not exist\nMultiple connection attempts failed.'
)


def test_missing_snapshot_database_is_recognised_without_sqlstate() -> None:
    error = DBAPIError("connect", None, Exception(MISSING_DB_MESSAGE))  # type: ignore[arg-type]
    assert snapshot_db.is_missing_database(error)
    other = DBAPIError("connect", None, Exception("connection refused"))  # type: ignore[arg-type]
    assert not snapshot_db.is_missing_database(other)


@pytest.fixture
def clean_snapshot_db(monkeypatch: pytest.MonkeyPatch) -> Generator[str, None, None]:
    assert TEST_DATABASE_URL is not None
    monkeypatch.delenv("SNAPSHOT_DATABASE_URL", raising=False)
    name = snapshot_db.snapshot_url(TEST_DATABASE_URL).database
    yield TEST_DATABASE_URL
    admin = create_engine(make_url(TEST_DATABASE_URL).set(database="postgres"))
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@needs_db
def test_fix_copies_live_state_and_survives_later_changes(clean_snapshot_db: str) -> None:
    live = create_engine(clean_snapshot_db)
    with live.connect() as connection:
        data = dump(connection)
        expected = sum(len(rows) for rows in data["tables"].values())

    assert snapshot_db.read_info(clean_snapshot_db) is None
    info = snapshot_db.fix(data, clean_snapshot_db, "teszt")

    assert info.rows == expected
    stored = snapshot_db.read_info(clean_snapshot_db)
    assert stored is not None
    assert (stored.label, stored.rows, stored.revision) == ("teszt", expected, data["revision"])

    # az élőben történő változás a másolatot nem érinti (visszagörgetve, az élő marad)
    copy = create_engine(snapshot_db.snapshot_url(clean_snapshot_db))
    with live.connect() as connection:
        transaction = connection.begin()
        connection.execute(text("INSERT INTO inventory_zone (code, name) VALUES ('T-9', 'Próba')"))
        with copy.connect() as snapshot:
            assert (
                snapshot.scalar(text("SELECT count(*) FROM inventory_zone WHERE code = 'T-9'")) == 0
            )
        transaction.rollback()
    copy.dispose()
    live.dispose()


@needs_db
def test_read_only_connection_rejects_writes(clean_snapshot_db: str) -> None:
    with create_engine(clean_snapshot_db).connect() as connection:
        snapshot_db.fix(dump(connection), clean_snapshot_db, None)

    # Pontosan úgy, ahogy a néző kapcsolódik, egy `read-write` élő címből: ezzel a libpq
    # minden hostot elutasítana, ha a néző címe nem `prefer-standby` lenne.
    live = make_url(clean_snapshot_db).update_query_dict({"target_session_attrs": "read-write"})
    read_only = create_engine(
        snapshot_db.viewer_url(live),
        connect_args={"options": "-c default_transaction_read_only=on"},
    )
    with read_only.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM inventory_zone")) is not None
    with read_only.connect() as connection, pytest.raises(InternalError) as error:
        connection.execute(text("INSERT INTO inventory_zone (code, name) VALUES ('X', 'X')"))
    assert getattr(error.value.orig, "sqlstate", None) == "25006"
    read_only.dispose()
