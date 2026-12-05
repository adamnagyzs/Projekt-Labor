"""Az eszközlista szűrője.

Külön modul, mert az eszközök és az összehasonlítás szerződése is kell hozzá, az
`inventory` pedig már importálja az `assets`-et.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from leltariv_contracts.assets import AssetStatus, SearchField
from leltariv_contracts.inventory import ComparisonCategory


class AssetFilter(BaseModel):
    """Az eszközlista minden szűrője. A lista, az export és a kliens is ezt használja."""

    zone: str | None = None
    q: str | None = None
    field: SearchField = "mind"
    asset_type_id: int | None = None
    room_id: UUID | None = None
    person_id: UUID | None = None
    status: AssetStatus | None = None
    main_only: bool = False
    multi_only: bool = False
    #: bruttó érték, Ft
    value_min: Decimal | None = Field(default=None, ge=0)
    value_max: Decimal | None = Field(default=None, ge=0)
    activated_from: date | None = None
    activated_to: date | None = None
    #: csak a felelős nélküli eszközök
    no_responsible: bool = False
    period_id: UUID | None = None
    #: a leltári eredmény az adott időszakban; `period_id` és `zone` kell hozzá
    period_result: ComparisonCategory | None = None

    def query_params(self) -> dict[str, str]:
        """A kliens ezzel küldi el: csak a beállított szűrő megy át, szövegként."""
        return {
            key: (str(value).lower() if isinstance(value, bool) else str(value))
            for key, value in self.model_dump(exclude_defaults=True).items()
        }
