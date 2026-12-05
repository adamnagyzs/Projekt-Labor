from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, status
from leltariv_infrastructure.db.models import AppUser
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from leltariv_server.services.passwords import verify_password

load_dotenv()

JWT_ALGORITHM = "HS256"


def required_env(name: str) -> str:
    """Kötelező szerverbeállítás, érthető hibaüzenettel.

    Közvetlen `os.environ[...]` helyett: hiányzó kulcsnál az KeyError-t dobna, amiből a
    kliens egy nyers 500-at lát, és a hibakeresés a bemutató közepén kezdődik.
    """
    value = os.environ.get(name)
    if not value:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                f"Hiányzó szerverbeállítás: {name}. "
                "Másold a .env.example fájlt .env néven, és töltsd ki."
            ),
        )
    return value


def get_current_user(
    authorization: str | None,
    session: Session,
) -> AppUser:
    """Bearer token validálása és az aktív alkalmazásfelhasználó lekérése."""
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Hiányzó vagy hibás Bearer token.",
        )

    token = authorization.removeprefix("Bearer ").strip()

    try:
        payload = jwt.decode(  # type: ignore[reportUnknownMemberType]
            token,
            required_env("JWT_SECRET"),
            algorithms=[JWT_ALGORITHM],
        )
        user_id = UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Érvénytelen vagy lejárt token.",
        ) from error

    # A frissítő token ugyanazzal a titokkal készül, tehát önmagában érvényes aláírású.
    # Ha nem zárnánk ki, egy hosszú életű refresh tokennel is lehetne kéréseket küldeni.
    if payload.get("type") == "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Frissítő tokennel nem lehet kérést hitelesíteni.",
        )

    user = session.scalar(select(AppUser).where(AppUser.id == user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inaktív vagy ismeretlen felhasználó.",
        )

    return user


def login(email: str, password: str, session: Session) -> tuple[str, str, AppUser]:
    user = session.scalar(select(AppUser).where(func.lower(AppUser.email) == email.strip().lower()))
    if (
        user is None
        or user.password_hash is None
        or not verify_password(password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Hibás e-mail-cím vagy jelszó.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A felhasználó le van tiltva.",
        )

    now = datetime.now(UTC)
    secret = required_env("JWT_SECRET")
    access_token = jwt.encode(  # type: ignore[reportUnknownMemberType]
        {"sub": str(user.id), "role": user.role, "iat": now, "exp": now + timedelta(hours=1)},
        secret,
        algorithm=JWT_ALGORITHM,
    )
    refresh_token = jwt.encode(  # type: ignore[reportUnknownMemberType]
        {"sub": str(user.id), "type": "refresh", "iat": now, "exp": now + timedelta(days=7)},
        secret,
        algorithm=JWT_ALGORITHM,
    )
    return access_token, refresh_token, user
