from pydantic import BaseModel, Field, field_validator, model_validator

MAX_QUESTIONS = 500


class DatasetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v


class QuestionIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    expected_answer: str | None = Field(default=None, max_length=5000)
    relevant_document_ids: list[int] = Field(default_factory=list, max_length=50)
    relevant_filenames: list[str] = Field(default_factory=list, max_length=50)   # import convenience

    @field_validator("question")
    @classmethod
    def _q(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("question must not be blank")
        return v

    @field_validator("relevant_document_ids")
    @classmethod
    def _unique(cls, v: list[int]) -> list[int]:
        return list(dict.fromkeys(v))


class QuestionsImport(BaseModel):
    questions: list[QuestionIn] = Field(min_length=1, max_length=MAX_QUESTIONS)


class RunIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    include_generation: bool = False
    config: dict = Field(default_factory=dict)   # AskRequest options without "query"; validated in the route

    @model_validator(mode="after")
    def _no_query(self):
        self.config.pop("query", None)
        return self
