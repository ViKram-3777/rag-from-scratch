from typing import Literal

from pydantic import Field

from app.schemas.query import AdvancedSearchRequest


class AskRequest(AdvancedSearchRequest):
    mode: Literal["standard", "self_rag", "crag"] = "standard"
    temperature: float = Field(0.1, ge=0, le=1)
    max_answer_tokens: int = Field(500, ge=64, le=2000)
    context_token_budget: int = Field(2500, ge=200, le=16000)   # estimated tokens for the context passages
    max_context_blocks: int = Field(5, ge=1, le=12)
    relevance_filter: Literal["none", "heuristic", "llm"] = "none"   # self_rag and crag always grade with the LLM
    verify_support: bool | None = None          # default: on for self_rag, off otherwise
    max_regenerations: int = Field(1, ge=0, le=2)   # retries after missing citations or unsupported claims
    max_corrections: int = Field(2, ge=0, le=3)     # CRAG corrective retrievals (rewrite, step_back, multi_query)