"""Routing evaluation: TP / FP / TN / FN and precision / recall / F1 per intent."""

from fastapi import APIRouter, Depends, HTTPException

from app.agents.intent import classify_with_rules
from app.api.deps import rate_limit
from app.core.security import require_api_key
from app.schemas.eval import EvalIn, EvalOut
from app.services.routing_eval import evaluate, load_default_cases

router = APIRouter(
    prefix="/v1/eval", tags=["eval"], dependencies=[Depends(require_api_key), Depends(rate_limit)]
)


@router.get("/routing/cases")
def default_cases() -> list[dict]:
    """The built-in labelled set (also a sample of the upload format)."""
    try:
        return load_default_cases()
    except FileNotFoundError as exc:
        raise HTTPException(404, "Built-in eval set not found") from exc


@router.post("/routing", response_model=EvalOut)
def run_routing_eval(body: EvalIn) -> dict:
    """Score the rule-based router (deterministic, no LLM cost) on uploaded or built-in cases."""
    if body.cases:
        cases, source = [c.model_dump(mode="json") for c in body.cases], "upload"
    else:
        cases, source = default_cases(), "built-in"
    return {"source": source, "classifier": "rules", **evaluate(cases, classify_with_rules)}
