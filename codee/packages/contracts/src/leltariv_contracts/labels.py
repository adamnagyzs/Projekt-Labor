from uuid import UUID

from pydantic import BaseModel, Field


class LabelRequest(BaseModel):
    #: legfeljebb 10 lap, laponként 24 címke
    asset_ids: list[UUID] = Field(min_length=1, max_length=240)
