"""A jogosultsági táblázat és a `require_permission` függőség, adatbázis nélkül."""

import pytest
from fastapi import HTTPException
from leltariv_contracts.auth import PERMISSIONS, can
from leltariv_infrastructure.db.models import AppUser
from leltariv_server.dependencies import require_permission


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
