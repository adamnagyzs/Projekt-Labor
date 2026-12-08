from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]

Role = Literal["ADMIN", "LELTAROZO", "OLVASO"]

ROLE_LABELS: dict[Role, str] = {
    "ADMIN": "Rendszergazda",
    "LELTAROZO": "Leltározó",
    "OLVASO": "Olvasó",
}

Permission = Literal["asset.edit", "scan", "status", "room.create", "label", "admin"]

PERMISSIONS: dict[Permission, frozenset[Role]] = {
    "asset.edit": frozenset({"ADMIN"}),
    "scan": frozenset({"ADMIN", "LELTAROZO"}),
    "status": frozenset({"ADMIN", "LELTAROZO"}),
    "room.create": frozenset({"ADMIN", "LELTAROZO"}),
    "label": frozenset({"ADMIN", "LELTAROZO"}),
    "admin": frozenset({"ADMIN"}),
}


def can(role: str, permission: Permission) -> bool:
    return role in PERMISSIONS[permission]


class LoginRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"email": "admin@leltariv.local", "password": "leltar2026"}]
        }
    )

    email: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    role: Role
    display_name: str


class UserOut(BaseModel):
    id: UUID
    email: str
    display_name: str
    role: Role
    is_active: bool


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=200, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: DisplayName
    role: Role
    password: str = Field(min_length=10, max_length=128)


class UserUpdate(BaseModel):
    display_name: DisplayName | None = None
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=128)
