from leltariv_domain.normalization import normalize_code
from leltariv_infrastructure.db.models import Asset, AssetCode, InventoryZone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

OWN_LABEL = "SAJAT_CIMKE"


def label_code(session: Session, asset: Asset) -> str:
    codes = session.scalars(select(AssetCode).where(AssetCode.asset_id == asset.id)).all()

    for code in codes:
        if code.code_type == "LELTARSZAM" and code.is_primary and code.code.isdigit():
            return code.code
    for code in codes:
        if code.code_type == OWN_LABEL:
            return code.code

    zone = session.get(InventoryZone, asset.zone_id)
    if zone is None:
        raise ValueError(f"Az eszköznek nincs körzete: {asset.asset_number}")
    prefix = f"9{zone.code}"
    session.flush()
    issued = session.scalar(
        select(func.count())
        .select_from(AssetCode)
        .where(AssetCode.zone_id == zone.id, AssetCode.code_type == OWN_LABEL)
    )
    new_code = f"{prefix}{(issued or 0) + 1:06d}"
    session.add(
        AssetCode(
            asset_id=asset.id,
            zone_id=zone.id,
            code=new_code,
            code_normalized=normalize_code(new_code),
            code_type=OWN_LABEL,
            is_primary=False,
        )
    )
    return new_code
