from datetime import datetime
from typing import Literal
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator, model_validator


class MetadataFilter(BaseModel):
    file_types: list[str] | None = Field(default=None, max_length=10)
    doc_classes: list[str] | None = Field(default=None, max_length=10)
    document_ids: list[int] | None = Field(default=None, max_length=200)
    meta: dict[str, str] | None = None        # e.g. {"author": "Ada", "title": "Alpha Guide"}, case-insensitive exact match
    uploaded_after: datetime | None = None     # upload time (document dates inside files are not stored yet)
    uploaded_before: datetime | None = None
    created_after: date | None = None    # the document's own creation date (PDF/DOCX), inclusive
    created_before: date | None = None   # inclusive; documents with no creation date never match

    @field_validator("meta")
    @classmethod
    def _meta_limits(cls, v):
        if v is not None:
            if len(v) > 10:
                raise ValueError("at most 10 metadata conditions")
            if any(len(k) > 64 or len(val) > 512 for k, val in v.items()):
                raise ValueError("metadata key/value too long")
        return v


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    method: Literal["dense", "sparse", "hybrid"] = "hybrid"   # ignored by /search/compare
    top_k: int = Field(5, ge=1, le=50)
    candidate_k: int = Field(50, ge=1, le=200)   # per-retriever candidates fed into fusion
    filters: MetadataFilter | None = None
    model: str | None = None                      # embedding model; defaults to the KB's model
    search_mode: Literal["auto", "exact", "ann"] = "auto"
    rrf_k: int = Field(60, ge=1, le=1000)
    dense_weight: float = Field(1.0, ge=0, le=10)
    sparse_weight: float = Field(1.0, ge=0, le=10)
    explain: bool = False                          # include the dense query's EXPLAIN plan in the trace

    @model_validator(mode="after")
    def _check(self):
        if self.candidate_k < self.top_k:
            raise ValueError("candidate_k must be >= top_k")
        return self