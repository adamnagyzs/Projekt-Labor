from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from leltariv_contracts.assets import AssetCreate, AssetDetail, AssetUpdate
from leltariv_domain.normalization import normalize_text
from leltariv_infrastructure.asset_import import (
    code_list,
    create_asset_codes,
    new_asset_code,
    serial_number_can_be_code,
)
from leltariv_infrastructure.db.models import (
    AppUser,
    Asset,
    AssetCode,
    AssetEdit,
    AssetType,
    InventoryZone,
)
from leltariv_infrastructure.db.session import get_db_session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from leltariv_server.api.assets import asset_detail
from leltariv_server.dependencies import require_permission

router = APIRouter(prefix="/api/v1/assets", tags=["assets"])

NUMBER_TAKEN = "Ez az eszközszám már szerepel a nyilvántartásban."
CODE_TAKEN = "Ez a leltárszám ebben a körzetben már foglalt."


def as_text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return str(value)


def conflict(session: Session, error: IntegrityError) -> HTTPException:
    session.rollback()
    taken = "uq_asset_number_sub_number" in str(error.orig)
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail=NUMBER_TAKEN if taken else CODE_TAKEN
    )


@router.post(
    "", response_model=AssetDetail, status_code=status.HTTP_201_CREATED, summary="Új eszköz"
)
def create_asset(
    request: AssetCreate,
    _user: AppUser = Depends(require_permission("asset.edit")),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> AssetDetail:
    zone = session.scalar(select(InventoryZone).where(InventoryZone.code == request.zone_code))
    if zone is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="A megadott körzet nem található."
        )
    if request.asset_type_id is not None and session.get(AssetType, request.asset_type_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="A megadott típus nem található."
        )

    asset = Asset(
        asset_number=request.asset_number,
        sub_number=request.sub_number,
        name=request.name,
        name_normalized=normalize_text(request.name),
        zone_id=zone.id,
        asset_type_id=request.asset_type_id,
        activated_on=request.activated_on,
        gross_value=request.gross_value,
        serial_number=request.serial_number,
        quantity=request.quantity,
    )
    session.add(asset)
    codes = code_list(request.inventory_number, request.asset_number, request.serial_number)
    try:
        session.flush()
        if request.inventory_number is not None:
            session.add(new_asset_code(asset, zone.id, *codes.pop(0)))
        create_asset_codes(session, asset=asset, zone=zone, codes=codes)
        session.commit()
    except IntegrityError as error:
        raise conflict(session, error) from error
    return asset_detail(session, asset.id)


@router.patch("/{asset_id}", response_model=AssetDetail, summary="Eszköz adatainak módosítása")
def update_asset(
    asset_id: UUID,
    request: AssetUpdate,
    user: AppUser = Depends(require_permission("asset.edit")),  # noqa: B008
    session: Session = Depends(get_db_session),  # noqa: B008
) -> AssetDetail:
    asset = session.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Az eszköz nem található."
        )

    for field, value in request.model_dump(exclude_unset=True).items():
        old, new = as_text(getattr(asset, field)), as_text(value)
        if old == new:
            continue
        session.add(
            AssetEdit(
                asset_id=asset.id, field=field, old_value=old, new_value=new, changed_by=user.id
            )
        )
        setattr(asset, field, value)
        if field == "name":
            asset.name_normalized = normalize_text(value)
        if field == "serial_number":
            update_serial_code(session, asset, value)

    session.commit()
    return asset_detail(session, asset.id)


def update_serial_code(session: Session, asset: Asset, serial_number: str | None) -> None:
    code = session.scalar(
        select(AssetCode).where(AssetCode.asset_id == asset.id, AssetCode.code_type == "GYARI_SZAM")
    )
    if code is not None:
        session.delete(code)
        session.flush()
    zone = session.get(InventoryZone, asset.zone_id) if asset.zone_id is not None else None
    if zone is not None and serial_number_can_be_code(serial_number):
        assert serial_number is not None
        create_asset_codes(
            session, asset=asset, zone=zone, codes=[(serial_number, "GYARI_SZAM", False)]
        )
