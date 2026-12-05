"""A pillanatkép-adatbázis: az élő adatbázis rögzített másolata, külön Postgres-adatbázisban.

Az élő adatbázis neve mellé `_snapshot` végű adatbázis kerül (alapból `leltariv_snapshot`),
ugyanabban a Postgres-példányban, így a replika azt is követi. Csak két esetben íródik:
a „Pillanatkép rögzítése” gombra, és automatikusan minden import előtt. Közben akármi
történik az élő adatbázissal, a rögzített állapot megmarad, és egy csak olvasható
szerverpéldányon (READ_ONLY=true) a klienssel meg is nézhető.

A tartalmat ugyanaz a dump/restore másolja, mint a pillanatkép-fájlokat; a rögzítés
idejét és megjegyzését az adatbázis megjegyzése (COMMENT ON DATABASE) tárolja, így a
táblák között nincs a másolatra jellemző sor, és a séma is pontosan az élőé.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Engine, create_engine, make_url, text
from sqlalchemy.orm import Session

from leltariv_infrastructure.db.snapshot import restore

SUFFIX = "_snapshot"


@dataclass(frozen=True)
class SnapshotDbInfo:
    database: str
    fixed_at: datetime
    label: str | None
    revision: str | None
    rows: int


def snapshot_url(live_url: str | URL) -> URL:
    """A pillanatkép-adatbázis címe: SNAPSHOT_DATABASE_URL, vagy az élő neve `_snapshot` véggel.

    A host-lista és a többi paraméter (target_session_attrs) változatlan marad, így a
    másolat írása is mindig a primaryre megy.
    """
    configured = os.environ.get("SNAPSHOT_DATABASE_URL")
    if configured:
        return make_url(configured)
    url = make_url(live_url)
    return url.set(database=f"{url.database}{SUFFIX}")


def viewer_url(live_url: str | URL) -> URL:
    """A csak olvasható nézőpéldány címe: a pillanatkép-adatbázis, a standbyt előnyben részesítve.

    A `read-write` itt nem maradhat: a néző kapcsolatai csak olvasható tranzakcióval indulnak,
    és a libpq ezt is „nem írhatónak” látja, tehát egyik hostot sem fogadná el. A
    `prefer-standby` a replikáról olvas, ha az fut, különben a primaryről.
    """
    return snapshot_url(live_url).update_query_dict({"target_session_attrs": "prefer-standby"})


def is_missing_database(error: BaseException) -> bool:
    """A hiba azt jelenti-e, hogy a kért adatbázis nem létezik (a pillanatkép még nem készült el).

    Kapcsolódáskor a psycopg nem ad SQLSTATE-et (a 3D000 csak lekérdezés közben jönne), ezért
    a szerver üzenetét is nézzük; több hostnál mindegyik ugyanezt mondja.
    """
    original = getattr(error, "orig", error)
    if getattr(original, "sqlstate", None) == "3D000":
        return True
    message = str(original)
    return "database" in message and "does not exist" in message


def _maintenance_engine(url: URL) -> Engine:
    """Kapcsolat a `postgres` adatbázishoz; a CREATE DATABASE csak tranzakción kívül megy."""
    return create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")


def ensure_database(url: URL) -> None:
    engine = _maintenance_engine(url)
    try:
        with engine.connect() as connection:
            exists = connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
            )
            if not exists:
                # A név a mi konfigurációnkból jön, nem a felhasználótól; idézőjelben is biztos.
                connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        engine.dispose()


def _alembic_config() -> Config:
    """A workspace alembic.ini-je: ALEMBIC_CONFIG, vagy a csomagtól felfelé az első találat."""
    configured = os.environ.get("ALEMBIC_CONFIG")
    if configured:
        return Config(configured)
    for folder in (Path.cwd(), *Path(__file__).resolve().parents):
        if (folder / "alembic.ini").is_file():
            config = Config(str(folder / "alembic.ini"))
            config.set_main_option("script_location", str(folder / "migrations"))
            return config
    raise RuntimeError("Nem található az alembic.ini; állítsd be az ALEMBIC_CONFIG-ot.")


def upgrade_schema(url: URL) -> None:
    """A pillanatkép-adatbázis sémája ugyanarra a migrációra, mint az élőé (a triggerekkel)."""
    config = _alembic_config()
    config.attributes["database_url"] = url.render_as_string(hide_password=False)
    command.upgrade(config, "head")


def fix(data: dict[str, Any], live_url: str | URL, label: str | None) -> SnapshotDbInfo:
    """Az élő adatbázis `data` dumpját (snapshot.dump) beírja a pillanatkép-adatbázisba.

    A régi tartalom csak akkor cserélődik, ha a teljes visszatöltés sikerült: a restore egy
    tranzakcióban fut, hiba esetén a korábbi rögzített állapot változatlan.
    """
    url = snapshot_url(live_url)
    ensure_database(url)
    upgrade_schema(url)

    # A restore a fájlból olvasott alakot várja (UUID, dátum szövegként): ugyanazon a
    # JSON-alakon megy át, mint a pillanatkép-fájl, így a két út biztosan ugyanazt tölti vissza.
    data = json.loads(json.dumps(data, ensure_ascii=False, default=str))
    engine = create_engine(url)
    try:
        with Session(engine) as session:
            counts = restore(session, data)
            session.commit()
    finally:
        engine.dispose()

    info = SnapshotDbInfo(
        database=url.database or "",
        fixed_at=datetime.now(UTC),
        label=label,
        revision=data.get("revision"),
        rows=sum(counts.values()),
    )
    _write_info(url, info)
    return info


def _write_info(url: URL, info: SnapshotDbInfo) -> None:
    payload = json.dumps(
        {
            "fixed_at": info.fixed_at.isoformat(),
            "label": info.label,
            "revision": info.revision,
            "rows": info.rows,
        },
        ensure_ascii=False,
    )
    engine = _maintenance_engine(url)
    try:
        with engine.connect() as connection:
            # A COMMENT nem fogad paramétert; az értéket a Postgres saját idézőjelezése védi.
            literal = connection.scalar(text("SELECT quote_literal(:p)"), {"p": payload})
            connection.execute(text(f'COMMENT ON DATABASE "{url.database}" IS {literal}'))
    finally:
        engine.dispose()


def read_info(live_url: str | URL) -> SnapshotDbInfo | None:
    """A legutóbbi rögzítés adatai, vagy None, ha még nem volt rögzítés."""
    url = snapshot_url(live_url)
    engine = _maintenance_engine(url)
    try:
        with engine.connect() as connection:
            comment = connection.scalar(
                text(
                    "SELECT shobj_description(oid, 'pg_database') FROM pg_database"
                    " WHERE datname = :name"
                ),
                {"name": url.database},
            )
    finally:
        engine.dispose()
    if not comment:
        return None
    try:
        stored = json.loads(comment)
        return SnapshotDbInfo(
            database=url.database or "",
            fixed_at=datetime.fromisoformat(stored["fixed_at"]),
            label=stored.get("label"),
            revision=stored.get("revision"),
            rows=int(stored.get("rows", 0)),
        )
    except (ValueError, KeyError, TypeError):
        # Kézzel átírt megjegyzés: nem ismerjük fel rögzítésként.
        return None
