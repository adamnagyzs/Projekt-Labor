import pytest
from fastapi import HTTPException
from leltariv_infrastructure.db.models import AppUser
from leltariv_server.services.auth import login
from leltariv_server.services.passwords import hash_password, verify_password
from sqlalchemy.orm import Session

from tests.test_db_rules import (  # noqa: F401  # pyright: ignore[reportUnusedImport]
    TEST_DATABASE_URL,
    db,
)

PASSWORD = "jelszo-2026-teszt"
needs_db = pytest.mark.skipif(TEST_DATABASE_URL is None, reason="TEST_DATABASE_URL nincs beállítva")


def test_password_hash() -> None:
    hashed = hash_password(PASSWORD)
    assert hashed != PASSWORD
    assert hashed.startswith("$argon2")
    assert verify_password(PASSWORD, hashed)
    assert not verify_password("rossz", hashed)


def login_status(session: Session, email: str, password: str) -> int:
    with pytest.raises(HTTPException) as error:
        login(email, password, session)
    return error.value.status_code


@needs_db
def test_login(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setenv("JWT_SECRET", "teszt-titok-legalabb-32-karakter-hosszu")
    active = AppUser(
        display_name="Aktív",
        role="LELTAROZO",
        email="aktiv@teszt.hu",
        password_hash=hash_password(PASSWORD),
    )
    disabled = AppUser(
        display_name="Tiltott",
        role="ADMIN",
        email="tiltott@teszt.hu",
        password_hash=hash_password(PASSWORD),
        is_active=False,
    )
    db.add_all([active, disabled])
    db.flush()

    access, refresh, user = login(" Aktiv@Teszt.hu", PASSWORD, db)
    assert user is active
    assert access and refresh and access != refresh

    assert login_status(db, "aktiv@teszt.hu", "rossz-jelszo") == 401
    assert login_status(db, "nincs@teszt.hu", PASSWORD) == 401
    assert login_status(db, "tiltott@teszt.hu", "rossz-jelszo") == 401
    assert login_status(db, "tiltott@teszt.hu", PASSWORD) == 403
