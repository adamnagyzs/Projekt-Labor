"""A címke kódja: amit az eszközre ragasztott vonalkód tartalmaz.

A szabály (a dolgozat Vonalkódcímke szakasza):

1. ha van elsődleges, csak számjegyekből álló leltárszám, az a kód;
2. különben, ha már van SAJAT_CIMKE kódja, az (az újranyomtatott címke ugyanazt kapja);
3. különben új kód: 9 + körzetkód + hatjegyű sorszám, SAJAT_CIMKE típussal felvéve.

Az egyediséget a meglévő (körzet, normalizált kód) megkötés őrzi; két egyidejű nyomtatásnál
az egyik commit IntegrityErrorral áll meg, ebből a végpont 409-et ad.
"""

from leltariv_domain.normalization import normalize_code
from leltariv_infrastructure.db.models import Asset, AssetCode, InventoryZone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

OWN_LABEL = "SAJAT_CIMKE"


def label_code(session: Session, asset: Asset) -> str:
    """Az eszköz címkekódja. Új kódot `session.add`-del felvesz, de nem commitol."""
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
    # A sorszám a körzet eddigi saját kódjai után jön. A session még nem commitolt kódjait
    # is látni kell (egy kérésben több eszköz), ezért előbb flush.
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
