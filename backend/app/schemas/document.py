from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.chunking.config import ChunkConfig


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kb_id: int
    filename: str
    file_type: str
    size_bytes: int
    status: str
    error: str | None
    doc_class: str | None
    chunk_config: dict
    stats: dict | None
    created_at: datetime
    meta: dict[str, str] = {}   # not named "metadata": that clashes with SQLAlchemy's Base.metadata


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    chunk_index: int
    level: str
    parent_chunk_id: int | None
    content: str
    start_char: int
    end_char: int


class PreviewRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    configs: list[ChunkConfig] = Field(min_length=1, max_length=6)