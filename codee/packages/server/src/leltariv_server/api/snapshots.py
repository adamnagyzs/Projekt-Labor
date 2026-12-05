"""Pillanatképek: az adatbázis állapota JSON-fájlban, listázva és visszatölthetően.

A fájlok a szerver gépén, a `SNAPSHOT_DIR` mappában vannak (alapból a workspace
`snapshots` mappájában). A fájlnév elején az időpont áll, így név szerint rendezve
időrendben vannak.

Mellettük van a pillanatkép-adatbázis (`/snapshot-db`): az élő adatbázis rögzített
másolata, amely csak a rögzítés gombra és import előtt változik, és egy csak olvasható
szerverpéldányon a klienssel meg is nézhető (leltariv_infrastructure.db.snapshot_db).
"""

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from leltariv_contracts.admin import RestoreResult, SnapshotCreate, SnapshotDbOut, SnapshotOut
from leltariv_infrastructure.db import snapshot_db
from leltariv_infrastructure.db.session import LIVE_DATABASE_URL, engine, get_db_session
from leltariv_infrastructure.db.snapshot import dump, restore
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from leltariv_server.dependencies import require_permission, require_writable

router = APIRouter(prefix="/api/v1", tags=["snapshots"])

FILE_NAME_PATTERN = re.compile(r"[\w.-]+\.json")


def snapshot_dir() -> Path:
    configured = os.environ.get("SNAPSHOT_DIR")
    # api → leltariv_server → src → server → packages → workspace
    path = Path(configured) if configured else Path(__file__).resolve().parents[5] / "snapshots"
    path.mkdir(parents=True, exist_ok=True)
    return path


def snapshot_out(path: Path) -> SnapshotOut:
    stat = path.stat()
    return SnapshotOut(
        file_name=path.name,
        created_at=datetime.fromtimestamp(stat.st_mtime, UTC),
        size_bytes=stat.st_size,
    )


def dump_live() -> dict[str, Any]:
    """Az élő adatbázis teljes tartalma.

    Külön kapcsolaton, REPEATABLE READ tranzakcióban olvas, hogy egy közben érkező
    beolvasás ne kerülhessen be félig (a munkamenete nélkül).
    """
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        return dump(connection)


def save_snapshot(label: str | None, data: dict[str, Any] | None = None) -> Path:
    """A mostani (vagy a már kiolvasott `data`) állapotot fájlba írja; az útvonalát adja vissza."""
    slug = re.sub(r"[^\w-]+", "-", label or "").strip("-")
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = snapshot_dir() / (f"{stamp}_{slug}.json" if slug else f"{stamp}.json")

    if data is None:
        data = dump_live()

    try:
        # "x": meglévő fájlt nem írunk felül
        with path.open("x", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, default=str)
    except FileExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ebben a másodpercben már készült ilyen nevű pillanatkép.",
        ) from exc
    return path


@router.get(
    "/snapshots",
    response_model=list[SnapshotOut],
    summary="A mentett pillanatképek, a legfrissebb elöl",
)
def list_snapshots(_admin: object = Depends(require_permission("admin"))) -> list[SnapshotOut]:  # noqa: B008
    paths = sorted(snapshot_dir().glob("*.json"), key=lambda p: p.name, reverse=True)
    return [snapshot_out(path) for path in paths]


@router.post(
    "/snapshots",
    response_model=SnapshotOut,
    status_code=status.HTTP_201_CREATED,
    summary="Pillanatkép mentése a mostani állapotról",
)
def create_snapshot(
    payload: SnapshotCreate,
    _admin: object = Depends(require_permission("admin")),  # noqa: B008
    _writable: None = Depends(require_writable),  # noqa: B008
) -> SnapshotOut:
    return snapshot_out(save_snapshot(payload.label))


def snapshot_db_out(info: snapshot_db.SnapshotDbInfo) -> SnapshotDbOut:
    return SnapshotDbOut(
        database=info.database,
        fixed_at=info.fixed_at,
        label=info.label,
        rows=info.rows,
    )


def fix_snapshot_db(label: str | None, data: dict[str, Any] | None = None) -> SnapshotDbOut:
    """Az élő állapotot (vagy a már kiolvasott `data`-t) beírja a pillanatkép-adatbázisba."""
    try:
        info = snapshot_db.fix(data if data is not None else dump_live(), LIVE_DATABASE_URL, label)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="A pillanatkép-adatbázisba nem sikerült írni; a korábbi rögzítés változatlan.",
        ) from exc
    return snapshot_db_out(info)


@router.get(
    "/snapshot-db",
    response_model=SnapshotDbOut | None,
    summary="A rögzített pillanatkép-adatbázis adatai (null, ha még nem volt rögzítés)",
)
def get_snapshot_db(_admin: object = Depends(require_permission("admin"))) -> SnapshotDbOut | None:  # noqa: B008
    info = snapshot_db.read_info(LIVE_DATABASE_URL)
    return snapshot_db_out(info) if info else None


@router.post(
    "/snapshot-db",
    response_model=SnapshotDbOut,
    summary="A mostani állapot rögzítése a pillanatkép-adatbázisba",
)
def create_snapshot_db(
    payload: SnapshotCreate,
    _admin: object = Depends(require_permission("admin")),  # noqa: B008
    _writable: None = Depends(require_writable),  # noqa: B008
) -> SnapshotDbOut:
    return fix_snapshot_db(payload.label or "kézi rögzítés")


@router.post(
    "/snapshots/{file_name}/restore",
    response_model=RestoreResult,
    summary="Az adatbázis visszaállítása egy pillanatképre",
)
def restore_snapshot(
    file_name: str,
    _admin: object = Depends(require_permission("admin")),  # noqa: B008
    _writable: None = Depends(require_writable),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> RestoreResult:
    # Csak a mappában lévő fájl jöhet szóba: a minta perjelet nem enged, tehát kilépni sem.
    path = snapshot_dir() / file_name
    if not FILE_NAME_PATTERN.fullmatch(file_name) or not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nincs ilyen pillanatkép.",
        )

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A pillanatkép sérült, nem olvasható JSON.",
        ) from exc

    backup = save_snapshot("visszatoltes-elott")
    try:
        rows = restore(session, data)
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return RestoreResult(file_name=file_name, rows=rows, backup=backup.name)
