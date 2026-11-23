from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.retrieval import SearchRequest

Technique = Literal["rewrite", "expand", "multi_query", "decompose", "step_back", "hyde", "classify"]
Strategy = Literal["none", "rewrite", "expand", "multi_query", "decompose", "step_back", "hyde", "auto"]


class TranslateRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    techniques: list[Technique] = Field(min_length=1, max_length=7)
    n: int = Field(3, ge=1, le=8)

    @field_validator("techniques")
    @classmethod
    def _unique(cls, v):
        return list(dict.fromkeys(v))


class SelfQueryRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)


class ContextOptions(BaseModel):
    expand_parents: bool = True          # child chunk -> its parent chunk
    window: int = Field(0, ge=0, le=3)   # neighbouring chunks on each side of a hit
    dedupe: bool = True                  # drop covered / near-duplicate hits
    coverage_threshold: float = Field(0.8, ge=0.5, le=1.0)


class ActiveOptions(BaseModel):
    max_rounds: int = Field(2, ge=1, le=4)      # extra retrieval rounds after the first
    max_followups: int = Field(2, ge=1, le=4)   # follow-up queries per round
    judge: Literal["llm", "heuristic"] = "llm"
    min_coverage: float = Field(0.8, ge=0.1, le=1.0)   # heuristic judge only


class AdvancedSearchRequest(SearchRequest):
    strategy: Strategy = "none"      # "auto" classifies the query and picks dense / sparse / hybrid
    n: int = Field(3, ge=1, le=8)    # variants (expand, multi_query) or max sub-questions (decompose)
    self_query: bool = False         # derive metadata filters from the question
    rerank: str | None = None        # reranker name, see GET /api/rerank-models
    rerank_top_n: int = Field(20, ge=1, le=100)   # candidates retrieved and rescored
    contextual: ContextOptions | None = None
    active: ActiveOptions | None = None

    @field_validator("rerank")
    @classmethod
    def _known_reranker(cls, v):
        if v is not None:
            from app.reranking.registry import CATALOG
            if v not in CATALOG:
                raise ValueError(f"Unknown reranker '{v}'. Available: {', '.join(CATALOG)}")
        return v