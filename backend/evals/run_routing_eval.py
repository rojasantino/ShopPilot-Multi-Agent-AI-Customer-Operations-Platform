"""Measure routing quality on a labelled set.

Run:  python -m evals.run_routing_eval [path/to/cases.jsonl]
Same scoring code as POST /v1/eval/routing and the Streamlit "Evaluation" page.
"""

import sys
from pathlib import Path

from app.agents.intent import classify_with_rules
from app.services.routing_eval import DEFAULT_CASES, evaluate, parse_jsonl


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CASES
    report = evaluate(parse_jsonl(path.read_text(encoding="utf-8")), classify_with_rules)

    print(f"{'intent':16s} {'TP':>4s} {'FP':>4s} {'TN':>4s} {'FN':>4s}  precision recall   f1")
    for label, m in report["per_label"].items():
        print(
            f"{label:16s} {m['tp']:4d} {m['fp']:4d} {m['tn']:4d} {m['fn']:4d}  "
            f"{m['precision']:9.2f} {m['recall']:6.2f} {m['f1']:4.2f}"
        )
    mi = report["micro"]
    print(f"{'(all labels)':16s} {mi['tp']:4d} {mi['fp']:4d} {mi['tn']:4d} {mi['fn']:4d}")
    print(
        f"\ncases={report['cases']}  exact-match accuracy={report['exact_match']:.1%}  "
        f"macro-F1={report['macro_f1']:.2f}"
    )
    for r in report["results"]:
        if not r["correct"]:
            print(
                f"  MISS: {r['message']!r}\n        gold={r['expected']} predicted={r['predicted']}"
            )


if __name__ == "__main__":
    main()
