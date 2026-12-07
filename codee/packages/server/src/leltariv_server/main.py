import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from leltariv_infrastructure.db.session import READ_ONLY
from leltariv_infrastructure.db.snapshot_db import is_missing_database
from sqlalchemy.exc import DataError, DBAPIError

from leltariv_server.api.asset_edits import router as asset_edits_router
from leltariv_server.api.asset_types import router as asset_types_router
from leltariv_server.api.assets import router as assets_router
from leltariv_server.api.auth import router as auth_router
from leltariv_server.api.exports import router as exports_router
from leltariv_server.api.health import router as health_router
from leltariv_server.api.history import router as history_router
from leltariv_server.api.imports import router as imports_router
from leltariv_server.api.inventory import router as inventory_router
from leltariv_server.api.labels import router as labels_router
from leltariv_server.api.periods import router as periods_router
from leltariv_server.api.persons import router as persons_router
from leltariv_server.api.rooms import router as rooms_router
from leltariv_server.api.snapshots import router as snapshots_router
from leltariv_server.api.statuses import router as statuses_router
from leltariv_server.api.users import router as users_router
from leltariv_server.api.zones import router as zones_router
from leltariv_server.dependencies import READ_ONLY_DETAIL

#: a Postgres hibakódja, ha csak olvasható tranzakcióban írnának
READ_ONLY_SQLSTATE = "25006"
UNEXPECTED_DETAIL = "Váratlan hiba történt, próbáld újra."
INVALID_VALUE_DETAIL = "Érvénytelen érték: túl nagy szám vagy nem megengedett karakter."

app = FastAPI(
    title="Leltárív API",
    version="0.1.0",
    description="Egyetemi eszközleltározó kliens-szerver rendszer API-ja.",
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(zones_router)
# az assets_router előtt kell: különben a /assets/{asset_id} fogná el a /assets/export.xlsx-et
app.include_router(exports_router)
app.include_router(assets_router)
app.include_router(asset_edits_router)
app.include_router(asset_types_router)
app.include_router(inventory_router)
app.include_router(rooms_router)
app.include_router(persons_router)
app.include_router(imports_router)
app.include_router(snapshots_router)
app.include_router(periods_router)
app.include_router(history_router)
app.include_router(statuses_router)
app.include_router(users_router)
app.include_router(labels_router)


@app.exception_handler(DBAPIError)
async def database_error(_request: Request, exc: DBAPIError) -> JSONResponse:
    """A csak olvasható példányon az írás érthető 409, nem 500; minden más hiba marad 500."""
    if getattr(exc.orig, "sqlstate", None) == READ_ONLY_SQLSTATE:
        return JSONResponse(status_code=409, content={"detail": READ_ONLY_DETAIL})
    if isinstance(exc, DataError):
        # pl. NUL bájt a szövegben vagy az oszlopba nem férő szám: a kérés hibás, nem a szerver
        return JSONResponse(status_code=422, content={"detail": INVALID_VALUE_DETAIL})
    if READ_ONLY and is_missing_database(exc):
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Még nincs rögzített pillanatkép. Az élő adatbázishoz bejelentkezve, "
                "az Adminisztráció oldalon rögzíthető; import előtt magától is elkészül."
            },
        )
    logging.getLogger("uvicorn.error").error("Adatbázishiba", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": UNEXPECTED_DETAIL})


@app.exception_handler(Exception)
async def unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    logging.getLogger("uvicorn.error").error("Váratlan hiba", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": UNEXPECTED_DETAIL})
