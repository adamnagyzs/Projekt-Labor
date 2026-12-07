from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, field_validator

CodeType = Literal["LELTARSZAM", "ESZKOZSZAM", "GYARI_SZAM", "SAJAT_CIMKE"]

#: A két végéről levágott szöveg: a csak szóközből álló érték így üres, tehát hibás.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

SearchField = Literal["mind", "nev", "LELTARSZAM", "ESZKOZSZAM", "GYARI_SZAM"]

#: Az eszköz állapota. Törlés nincs: a selejtezett vagy elveszett eszköz sora megmarad, csak
#: az állapota változik. Ugyanezek az értékek a `leltariv_domain.comparison`-ben (teszt
#: ellenőrzi) és az adatbázis `ck_asset_status` megkötésében.
AssetStatus = Literal["ACTIVE", "SCRAPPED", "LOST", "STOLEN", "OTHER"]

#: a felületen megjelenő nevek; a kliens innen veszi, ne írja át saját szövegre
STATUS_LABELS: dict[AssetStatus, str] = {
    "ACTIVE": "Aktív",
    "SCRAPPED": "Selejtezett",
    "LOST": "Elveszett",
    "STOLEN": "Ellopott",
    "OTHER": "Egyéb (nem használt)",
}


class AssetCodeOut(BaseModel):
    code: str
    code_type: CodeType
    is_primary: bool


class PersonOut(BaseModel):
    id: UUID
    name: str
    org_unit: str | None = None


class AssetListItem(BaseModel):
    id: UUID
    asset_number: str
    sub_number: int
    name: str
    zone_code: str
    inventory_number: str | None = None
    quantity: int = 1
    activated_on: date | None = None
    serial_number: str | None = None
    asset_type: str | None = None
    #: a jelenlegi felelős neve
    responsible: str | None = None
    status: AssetStatus = "ACTIVE"
    gross_value: Decimal | None = None


class AssetPage(BaseModel):
    items: list[AssetListItem]
    total: int
    page: int
    page_size: int


class AssetDetail(BaseModel):
    """Egy eszköz adatlapja: a kódjai és, ha főeszköz, a tartozékai."""

    id: UUID
    asset_number: str
    sub_number: int
    name: str
    zone_code: str
    quantity: int
    activated_on: date | None = None
    serial_number: str | None = None
    asset_type: str | None = None
    asset_type_id: int | None = None
    #: ahol az aktív időszakban utoljára beolvasták (vissza nem vont beolvasással)
    room: str | None = None
    responsible: PersonOut | None = None
    codes: list[AssetCodeOut]
    accessories: list[AssetListItem]
    status: AssetStatus = "ACTIVE"
    inventory_number: str | None = None
    gross_value: Decimal | None = None


class AssetCreate(BaseModel):
    asset_number: str = Field(min_length=1, max_length=20, pattern=r"^\d+$")
    sub_number: int = Field(default=0, ge=0)
    name: Name
    zone_code: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1)
    inventory_number: str | None = Field(default=None, max_length=30)
    serial_number: str | None = Field(default=None, max_length=100)
    asset_type_id: int | None = None
    activated_on: date | None = None
    gross_value: Decimal | None = Field(default=None, ge=0)


EditField = Literal["name", "quantity", "serial_number", "activated_on", "gross_value"]


class AssetUpdate(BaseModel):
    name: Name | None = None
    quantity: int | None = Field(default=None, ge=1)
    serial_number: str | None = Field(default=None, max_length=100)
    activated_on: date | None = None
    gross_value: Decimal | None = Field(default=None, ge=0)

    @field_validator("name", "quantity")
    @classmethod
    def not_null(cls, value: object) -> object:
        """A név és a mennyiség kihagyható, de null nem lehet: az oszlop kötelező."""
        if value is None:
            raise ValueError("nem lehet üres")
        return value


class AssetTypeOut(BaseModel):
    id: int
    name: str


class AssetTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class AssetTypeSet(BaseModel):
    asset_type_id: int


class ResponsibleSet(BaseModel):
    person_id: UUID


class StatusChangeCreate(BaseModel):
    """Állapotváltás kérése. Az indoklás kötelező: a történetben ez magyarázza a váltást."""

    status: AssetStatus
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class StatusChangeOut(BaseModel):
    id: UUID
    asset_id: UUID
    old_status: AssetStatus
    new_status: AssetStatus
    reason: str
    changed_at: datetime
    #: a váltást rögzítő felhasználó megjelenített neve
    changed_by: str | None = None


#: CREATED: felvétel importtal; STATUS: állapotváltás; RESPONSIBLE: felelős lett;
HistoryKind = Literal["CREATED", "STATUS", "RESPONSIBLE", "SCAN", "UNDO", "EDIT"]


class HistoryEntry(BaseModel):
    """Az eszköz történetének egy sora. A `text` a felhasználónak szól, a szerver állítja elő."""

    at: datetime
    kind: HistoryKind
    text: str
    by: str | None = None
    #: beolvasásnál a leltári időszak neve
    period: str | None = None
