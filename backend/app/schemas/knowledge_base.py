from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class KBCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    embedding_model: str | None = None   # defaults to DEFAULT_EMBEDDING_MODEL


class KBOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str | None
    embedding_model: str
    created_at: datetime