from uuid import UUID

from pydantic import BaseModel, ConfigDict


class Attachment(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    content_type: str
    size: int
