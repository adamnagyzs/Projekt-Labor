"""A végpontok közös FastAPI-függőségei.

Azért külön modul, mert a hitelesítés minden router számára kell. Ha az egyik
erőforrás-router tartja, a többinek onnan kellene importálnia, és az olyan csatolást
hozna létre az eszközlista és a körzetek között, aminek semmi köze a tartalmukhoz.
"""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from leltariv_contracts.auth import Permission, can
from leltariv_infrastructure.db.models import AppUser
from leltariv_infrastructure.db.session import READ_ONLY, get_db_session
from sqlalchemy.orm import Session

from leltariv_server.services.auth import get_current_user


def require_current_user(
    authorization: Annotated[str | None, Header()] = None,
    session: Session = Depends(get_db_session),  # noqa: B008
) -> AppUser:
    """A kérés Bearer tokenjéhez tartozó aktív felhasználó, vagy 401."""
    return get_current_user(authorization, session)


#: a csak olvasható szerverpéldány válasza minden írásra (ld. main.py és require_writable)
READ_ONLY_DETAIL = (
    "Ez a rögzített pillanatkép, csak olvasható. Módosítani az élő adatbázisban lehet."
)


def require_writable() -> None:
    """A csak olvasható példányon (READ_ONLY) az írás előtt 409.

    Az adatbázis amúgy is elutasítaná, de ezek a végpontok előbb fájlt írnak, vagy egy
    másik adatbázisba (a pillanatkép-adatbázisba) írnának; ott a hibának korábban kell jönnie.
    """
    if READ_ONLY:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=READ_ONLY_DETAIL)


def require_admin(user: AppUser = Depends(require_current_user)) -> AppUser:  # noqa: B008
    """Csak rendszergazda: az import és a visszatöltés az egész adatbázist érinti."""
    if user.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Ehhez rendszergazdai jogosultság kell.",
        )
    return user


#: a hiányzó jogosultság válasza mindenhol ugyanaz
FORBIDDEN_DETAIL = "Ehhez nincs jogosultságod."


def require_permission(permission: Permission) -> Callable[..., AppUser]:
    """FastAPI-függőség: a bejelentkezett felhasználó, ha a szerepköre megengedi, különben 403.

    Hogy ki mit tehet, az a `leltariv_contracts.auth.PERMISSIONS` táblázatban van; a kliens
    ugyanebből rejti el a gombokat.
    """

    def dependency(user: AppUser = Depends(require_current_user)) -> AppUser:  # noqa: B008
        if not can(user.role, permission):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_DETAIL)
        return user

    return dependency
