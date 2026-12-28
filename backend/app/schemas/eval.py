"""Request/response models for the routing evaluation endpoint."""

from pydantic import BaseModel, Field

from app.schemas.intent import Intent


class EvalCase(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    intents: list[Intent] = Field(default_factory=list)


class EvalIn(BaseModel):
    # Empty / omitted -> the built-in evals/routing_cases.jsonl set.
    cases: list[EvalCase] = Field(default_factory=list, max_length=5000)


class LabelMetrics(BaseModel):
    tp: int
    fp: int
    tn: int
    fn: int
    support: int
    precision: float
    recall: float
    f1: float
    specificity: float
    accuracy: float


class CaseResult(BaseModel):
    message: str
    expected: list[str]
    predicted: list[str]
    correct: bool


class EvalOut(BaseModel):
    source: str
    classifier: str
    cases: int
    labels: list[str]
    exact_match: float
    macro_precision: float
    macro_recall: float
    macro_f1: float
    micro: LabelMetrics
    per_label: dict[str, LabelMetrics]
    matrix: dict[str, dict[str, int]]
    results: list[CaseResult]
