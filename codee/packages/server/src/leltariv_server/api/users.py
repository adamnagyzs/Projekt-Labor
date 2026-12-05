from typing import cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from leltariv_contracts.auth import Role, UserCreate, UserOut, UserUpdate
from leltariv_infrastructure.db.models import AppUser
from leltariv_infrastructure.db.session import get_db_session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from leltariv_server.dependencies import require_permission
from leltariv_server.services.passwords import hash_password

router = APIRouter(prefix="/api/v1/users", tags=["users"])

EMAIL_TAKEN = "Ez az e-mail-cím már foglalt."
SELF_LOCKOUT = "Saját magadat nem tilthatod le, és a szerepköröd sem veheted el."


def user_out(user: AppUser) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email or "",
        display_name=user.display_name or "",
        role=cast(Role, user.role),
        is_active=user.is_active,
    )


def commit_user(session: Session, user: AppUser) -> UserOut:
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_TAKEN) from error
    session.refresh(user)
    return user_out(user)


@router.get("", response_model=list[UserOut], summary="Felhasználók")
def list_users(
    _admin: AppUser = Depends(require_permission("admin")),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> list[UserOut]:
    users = session.scalars(select(AppUser).order_by(AppUser.display_name)).all()
    return [user_out(user) for user in users]


@router.post(
    "",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Új felhasználó",
)
def create_user(
    request: UserCreate,
    _admin: AppUser = Depends(require_permission("admin")),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> UserOut:
    user = AppUser(
        display_name=request.display_name,
        role=request.role,
        email=request.email.strip().lower(),
        password_hash=hash_password(request.password),
        is_active=True,
    )
    session.add(user)
    return commit_user(session, user)


@router.patch(
    "/{user_id}",
    response_model=UserOut,
    summary="Felhasználó módosítása, letiltása",
)
def update_user(
    user_id: UUID,
    request: UserUpdate,
    admin: AppUser = Depends(require_permission("admin")),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> UserOut:
    user = session.get(AppUser, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="A felhasználó nem található."
        )
    if user.id == admin.id and (
        request.is_active is False or (request.role is not None and request.role != "ADMIN")
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=SELF_LOCKOUT)

    if request.display_name is not None:
        user.display_name = request.display_name
    if request.role is not None:
        user.role = request.role
    if request.is_active is not None:
        user.is_active = request.is_active
    if request.password is not None:
        user.password_hash = hash_password(request.password)
    return commit_user(session, user)
