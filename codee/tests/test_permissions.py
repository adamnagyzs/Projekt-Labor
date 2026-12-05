from collections.abc import Callable

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from leltariv_contracts.auth import PERMISSIONS, can
from leltariv_infrastructure.db.models import AppUser
from leltariv_server.dependencies import FORBIDDEN_DETAIL, require_permission
from leltariv_server.main import app


def test_reader_can_only_read() -> None:
    assert not any(can("OLVASO", permission) for permission in PERMISSIONS)
    assert all(can("ADMIN", permission) for permission in PERMISSIONS)
    assert can("LELTAROZO", "scan")
    assert not can("LELTAROZO", "asset.edit")
    assert not can("LELTAROZO", "admin")


@pytest.mark.parametrize("permission", sorted(PERMISSIONS))
def test_require_permission(permission: str) -> None:
    dependency = require_permission(permission)  # type: ignore[arg-type]
    for role in ("ADMIN", "LELTAROZO", "OLVASO"):
        user = AppUser(display_name=role, role=role)
        if can(role, permission):  # type: ignore[arg-type]
            assert dependency(user=user) is user
        else:
            with pytest.raises(HTTPException) as error:
                dependency(user=user)
            assert error.value.status_code == 403


WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
PUBLIC_WRITES = {"/api/v1/auth/login"}


def write_routes() -> list[APIRoute]:
    return [
        route
        for route in app.routes
        if isinstance(route, APIRoute)
        and set(route.methods or ()) & WRITE_METHODS
        and route.path not in PUBLIC_WRITES
    ]


def permission_checks(route: APIRoute) -> list[Callable[..., AppUser]]:
    return [
        d.call
        for d in route.dependant.dependencies
        if d.call is not None
        and getattr(d.call, "__qualname__", "") == "require_permission.<locals>.dependency"
    ]


def test_every_write_endpoint_checks_permission() -> None:
    reader = AppUser(display_name="Olvasó", role="OLVASO")
    for route in write_routes():
        checks = permission_checks(route)
        assert checks, f"{route.path} {route.methods}: nincs require_permission"
        for check in checks:
            with pytest.raises(HTTPException) as error:
                check(user=reader)
            assert error.value.status_code == 403
            assert error.value.detail == FORBIDDEN_DETAIL
