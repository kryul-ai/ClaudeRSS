from pydantic import BaseModel, Field


class ProblemErrorItem(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class Problem(BaseModel):
    """RFC 9457 problem details + машинный `code` (раздел 7.1 ТЗ)."""

    type: str
    title: str
    status: int
    code: str
    detail: str | None = None
    errors: list[ProblemErrorItem] = Field(default_factory=list)
