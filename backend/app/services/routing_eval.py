"""Routing evaluation: score an intent classifier against labelled cases.

Multi-label, one-vs-rest per intent: for every case and every intent label we count
TP (predicted & expected), FP (predicted, not expected), FN (expected, not predicted)
and TN (neither). Shared by the CLI (evals/run_routing_eval.py) and POST /v1/eval/routing,
so both always report the same numbers.
"""

import json
from collections.abc import Callable, Iterable
from pathlib import Path

from app.schemas.intent import CANONICAL_ORDER, IntentResult

LABELS = [i.value for i in CANONICAL_ORDER]
DEFAULT_CASES = Path(__file__).resolve().parents[2] / "evals" / "routing_cases.jsonl"


def _ratio(num: float, den: float) -> float:
    return num / den if den else 0.0


def _metrics(tp: int, fp: int, tn: int, fn: int) -> dict:
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "support": tp + fn,
        "precision": precision,
        "recall": recall,
        "f1": _ratio(2 * precision * recall, precision + recall),
        "specificity": _ratio(tn, tn + fp),
        "accuracy": _ratio(tp + tn, tp + fp + tn + fn),
    }


def load_default_cases() -> list[dict]:
    return parse_jsonl(DEFAULT_CASES.read_text(encoding="utf-8"))


def parse_jsonl(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def evaluate(cases: Iterable[dict], classifier: Callable[[str], IntentResult]) -> dict:
    """cases: [{"message": str, "intents": [label, ...]}]. Returns counts, metrics and per-case rows."""
    counts = {label: {"tp": 0, "fp": 0, "tn": 0, "fn": 0} for label in LABELS}
    # rows = expected label, columns = predicted label (multi-label co-occurrence)
    matrix = {g: dict.fromkeys(LABELS + ["none"], 0) for g in LABELS + ["none"]}
    results, exact = [], 0

    for case in cases:
        gold = set(case["intents"])
        predicted = {i.value for i in classifier(case["message"]).intents}
        correct = predicted == gold
        exact += correct
        results.append(
            {
                "message": case["message"],
                "expected": [label for label in LABELS if label in gold],
                "predicted": [label for label in LABELS if label in predicted],
                "correct": correct,
            }
        )
        for label, c in counts.items():
            if label in predicted:
                c["tp" if label in gold else "fp"] += 1
            else:
                c["fn" if label in gold else "tn"] += 1
        for g in gold or {"none"}:
            for p in predicted or {"none"}:
                matrix[g][p] += 1

    per_label = {label: _metrics(**c) for label, c in counts.items()}
    totals = {k: sum(c[k] for c in counts.values()) for k in ("tp", "fp", "tn", "fn")}
    micro = _metrics(**totals)
    n = len(results)
    return {
        "cases": n,
        "labels": LABELS,
        "exact_match": _ratio(exact, n),
        "macro_precision": _ratio(sum(m["precision"] for m in per_label.values()), len(LABELS)),
        "macro_recall": _ratio(sum(m["recall"] for m in per_label.values()), len(LABELS)),
        "macro_f1": _ratio(sum(m["f1"] for m in per_label.values()), len(LABELS)),
        "micro": micro,
        "per_label": per_label,
        "matrix": matrix,
        "results": results,
    }
