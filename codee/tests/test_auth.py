import pytest
from fastapi import HTTPException
from leltariv_contracts.auth import UserCreate, UserUpdate
from leltariv_infrastructure.db.models import AppUser
from leltariv_server.api.users import create_user, list_users, update_user
from leltariv_server.services.auth import login
from leltariv_server.services.passwords import hash_password, verify_password
from sqlalchemy.orm import Session

from tests import test_db_rules

TEST_DATABASE_URL = test_db_rules.TEST_DATABASE_URL
db = test_db_rules.db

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
def test_login(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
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


@needs_db
def test_users_api(db: Session) -> None:
    admin = AppUser(display_name="Admin", role="ADMIN", email="admin@teszt.hu")
    db.add(admin)
    db.flush()

    created = create_user(
        UserCreate(email="Uj@Teszt.hu", display_name="Új", role="OLVASO", password=PASSWORD),
        admin,
        db,
    )
    assert created.email == "uj@teszt.hu"
    assert created.id in {user.id for user in list_users(admin, db)}
    stored = db.get(AppUser, created.id)
    assert stored is not None and stored.password_hash != PASSWORD

    with pytest.raises(HTTPException) as error:
        create_user(
            UserCreate(email="uj@teszt.hu", display_name="Más", role="ADMIN", password=PASSWORD),
            admin,
            db,
        )
    assert error.value.status_code == 409

    changed = update_user(created.id, UserUpdate(role="LELTAROZO", is_active=False), admin, db)
    assert changed.role == "LELTAROZO" and not changed.is_active

    for request in (UserUpdate(is_active=False), UserUpdate(role="OLVASO")):
        with pytest.raises(HTTPException) as error:
            update_user(admin.id, request, admin, db)
        assert error.value.status_code == 409
