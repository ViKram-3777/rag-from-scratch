from typing import Literal

from pydantic import BaseModel, Field, model_validator

Strategy = Literal["fixed", "recursive", "sentence", "semantic", "parent_child"]


class ChunkConfig(BaseModel):
    strategy: Strategy = "recursive"
    chunk_size: int = Field(800, ge=100, le=8000)   # chars; child size for parent_child
    overlap: int = Field(100, ge=0)
    parent_size: int = Field(2400, ge=200, le=32000)  # parent_child only
    breakpoint_percentile: float = Field(90, ge=50, le=99)  # semantic only

    @model_validator(mode="after")
    def _check(self):
        if self.overlap >= self.chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")
        if self.strategy == "parent_child" and self.parent_size <= self.chunk_size:
            raise ValueError("parent_size must be larger than chunk_size")
        return self