from fastapi import APIRouter, HTTPException, status
from leltariv_infrastructure.db.session import READ_ONLY, engine
from leltariv_infrastructure.db.snapshot_db import is_missing_database
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    summary="A szerver és az adatbázis működési állapota",
)
def health() -> dict[str, str]:
    """Hitelesítés nélküli állapotellenőrzés.

    Az adatbázist is megkérdezi, nem csak azt jelzi, hogy a folyamat él. Enélkül a
    végpont akkor is 200-at adna, ha a Postgres áll, és a hiba csak az első valódi
    kérésnél derülne ki — kérésenként újra, ötszázas hibaként. Így egyetlen hívásból
    megkülönböztethető a három eset: nincs válasz (a szerver áll), 503 (az adatbázis
    nem érhető el), 200 (minden rendben).
    """
    try:
        with engine.connect() as connection:
            standby = connection.scalar(text("SELECT pg_is_in_recovery()"))
    except SQLAlchemyError as error:
        if READ_ONLY and is_missing_database(error):
            # A néző él, csak még nincs mit mutatnia: ez nem hiba, a konténer legyen egészséges.
            return {"status": "ok", "database": "nincs még rögzítés", "mode": "read_only"}
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Az adatbázis nem érhető el.",
        ) from error

    return {
        "status": "ok",
        "database": "ok",
        # melyik adatbázis-konténerhez kapcsolódott: átállás után is látszik, hogy él
        "database_role": "standby" if standby else "primary",
        # a csak olvasható példány a rögzített pillanatképet mutatja; a kliens ezt jelzi
        "mode": "read_only" if READ_ONLY else "live",
    }
