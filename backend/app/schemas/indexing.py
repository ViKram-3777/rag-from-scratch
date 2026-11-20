from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ModelInfo(BaseModel):
    name: str
    provider: str
    dim: int
    metric: str
    hf_id: str | None
    description: str


class EmbedRequest(BaseModel):
    model: str


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kb_id: int
    document_id: int
    model: str = ""
    status: str
    attempts: int
    error: str | None
    chunks_total: int
    chunks_done: int
    chunks_new: int
    embed_ms: float
    wall_ms: float
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class BenchmarkRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=100)
    models: list[str] = Field(min_length=1, max_length=4)