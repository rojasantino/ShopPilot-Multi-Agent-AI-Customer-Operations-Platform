"""Routing evaluation dashboard: upload labelled messages, see TP / FP / TN / FN, metrics and misses."""

import io
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from api_client import ApiError, ShopPilotClient

st.set_page_config(page_title="Evaluation", page_icon="📊", layout="wide")

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "routing_cases_sample.jsonl"
OUTCOMES = ["TP", "FP", "TN", "FN"]
# Categorical slots 1-4 of the validated palette, fixed order (colour follows the outcome).
OUTCOME_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]
METRIC_COLORS = ["#257de0", "#f47230", "#00b894"]
SEQ_RANGE = ["#eaf3fe", "#0e3d7e"]  # sequential blue, light -> dark
OUTCOME_HELP = {
    "TP": "True positive: intent expected and predicted",
    "FP": "False positive: predicted, but not expected",
    "TN": "True negative: not expected, not predicted",
    "FN": "False negative: expected, but missed",
}

client = ShopPilotClient()


# ---------------------------------------------------------------- input parsing
def parse_upload(name: str, data: bytes) -> list[dict]:
    """JSONL / JSON array / CSV with columns `message` and `intents`."""
    text = data.decode("utf-8-sig")
    if name.endswith(".csv"):
        df = pd.read_csv(io.StringIO(text), dtype=str).fillna("")
        missing = {"message", "intents"} - set(df.columns.str.strip().str.lower())
        if missing:
            raise ValueError(f"CSV needs columns 'message' and 'intents' (missing: {', '.join(missing)})")
        df.columns = df.columns.str.strip().str.lower()
        return [{"message": r.message, "intents": _split_intents(r.intents)} for r in df.itertuples()]
    if name.endswith(".json"):
        rows = json.loads(text)
    else:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not isinstance(rows, list):
        raise ValueError("JSON must be a list of {message, intents} objects")
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict) or "message" not in r:
            raise ValueError(f"Row {i}: each row needs a 'message' and an 'intents' list")
        if isinstance(r.get("intents"), str):
            r["intents"] = _split_intents(r["intents"])
        r.setdefault("intents", [])
    return rows


def _split_intents(value: str) -> list[str]:
    value = value.strip()
    if value.startswith("["):
        return json.loads(value)
    return [v.strip() for v in value.replace("|", ";").replace(",", ";").split(";") if v.strip()]


@st.cache_data(show_spinner=False, ttl=600)
def run_eval(cases_json: str) -> dict:
    return client.eval_routing(json.loads(cases_json))


# ---------------------------------------------------------------- charts
def outcome_frame(report: dict, labels: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        {"intent": label, "outcome": o, "count": report["per_label"][label][o.lower()]}
        for label in labels
        for o in OUTCOMES
    )


def chart_outcomes(report: dict, labels: list[str], height: int) -> alt.Chart:
    df = outcome_frame(report, labels)
    df["order"] = df["outcome"].map(OUTCOMES.index)
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4, stroke="white", strokeWidth=2)
        .encode(
            y=alt.Y("intent:N", sort=labels, title=None),
            x=alt.X("count:Q", stack="zero", title="Count (cases × intent)"),
            color=alt.Color(
                "outcome:N",
                scale=alt.Scale(domain=OUTCOMES, range=OUTCOME_COLORS),
                legend=alt.Legend(orient="top", title=None),
            ),
            order=alt.Order("order:Q"),
            tooltip=["intent", "outcome", "count"],
        )
        .properties(height=height)
    )


def chart_confusion(report: dict, labels: list[str], height: int) -> alt.Chart:
    rows = []
    for label in labels:
        m = report["per_label"][label]
        rows += [
            {"intent": label, "actual": "Yes", "predicted": "Yes", "cell": "TP", "count": m["tp"]},
            {"intent": label, "actual": "Yes", "predicted": "No", "cell": "FN", "count": m["fn"]},
            {"intent": label, "actual": "No", "predicted": "Yes", "cell": "FP", "count": m["fp"]},
            {"intent": label, "actual": "No", "predicted": "No", "cell": "TN", "count": m["tn"]},
        ]
    df = pd.DataFrame(rows)
    top = max(int(df["count"].max()), 1)
    size = max(70, min(140, height // 2 - 20))
    base = alt.Chart().encode(
        x=alt.X("predicted:N", sort=["Yes", "No"], title="Predicted", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("actual:N", sort=["Yes", "No"], title="Expected"),
    )
    cells = base.mark_rect(stroke="white", strokeWidth=2, cornerRadius=4).encode(
        color=alt.Color("count:Q", scale=alt.Scale(domain=[0, top], range=SEQ_RANGE), legend=None),
        tooltip=["intent", "cell", "count"],
    )
    text = (
        base.mark_text(fontSize=13, fontWeight="bold")
        .encode(
            text=alt.Text("label:N"),
            color=alt.condition(f"datum.count > {top / 2}", alt.value("white"), alt.value("#191919")),
        )
        .transform_calculate(label="datum.cell + ' ' + datum.count")
    )
    return (
        alt.layer(cells, text, data=df)
        .properties(width=size, height=size)
        .facet(facet=alt.Facet("intent:N", sort=labels, title=None), columns=min(4, len(labels)))
    )


def chart_metrics(report: dict, labels: list[str], height: int) -> alt.Chart:
    names = ["precision", "recall", "f1"]
    df = pd.DataFrame(
        {"intent": label, "metric": n, "value": report["per_label"][label][n]}
        for label in labels
        for n in names
    )
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4, stroke="white", strokeWidth=2)
        .encode(
            x=alt.X("intent:N", sort=labels, title=None, axis=alt.Axis(labelAngle=0)),
            xOffset=alt.XOffset("metric:N", sort=names),
            y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1]), title="Score", axis=alt.Axis(format="%")),
            color=alt.Color(
                "metric:N",
                sort=names,
                scale=alt.Scale(domain=names, range=METRIC_COLORS),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=["intent", "metric", alt.Tooltip("value:Q", format=".1%")],
        )
        .properties(height=height)
    )


def chart_matrix(report: dict, labels: list[str], height: int) -> alt.Chart:
    axis = labels + ["none"]
    df = pd.DataFrame(
        {"expected": g, "predicted": p, "count": report["matrix"][g][p]} for g in axis for p in axis
    )
    top = max(int(df["count"].max()), 1)
    base = alt.Chart(df).encode(
        x=alt.X("predicted:N", sort=axis, title="Predicted", axis=alt.Axis(labelAngle=-30)),
        y=alt.Y("expected:N", sort=axis, title="Expected"),
    )
    return (
        base.mark_rect(stroke="white", strokeWidth=2, cornerRadius=3).encode(
            color=alt.Color("count:Q", scale=alt.Scale(domain=[0, top], range=SEQ_RANGE), title="Cases"),
            tooltip=["expected", "predicted", "count"],
        )
        + base.mark_text(fontSize=12).encode(
            text=alt.condition("datum.count > 0", "count:Q", alt.value("")),
            color=alt.condition(f"datum.count > {top / 2}", alt.value("white"), alt.value("#191919")),
        )
    ).properties(height=height)


CHARTS = {
    "outcomes": (
        "TP / FP / TN / FN per intent",
        chart_outcomes,
        "Each case is scored once per intent, so every bar sums to the number of cases.",
    ),
    "confusion": (
        "Confusion matrix per intent",
        chart_confusion,
        "One-vs-rest 2×2 grid for every intent. Darker = more cases.",
    ),
    "metrics": (
        "Precision · Recall · F1",
        chart_metrics,
        "Precision = TP/(TP+FP) · Recall = TP/(TP+FN) · F1 = their harmonic mean.",
    ),
    "matrix": (
        "Expected vs predicted intent",
        chart_matrix,
        "Off-diagonal cells show which intent was confused with which. 'none' = no intent.",
    ),
}


@st.dialog("Expanded view", width="large")
def expand(key: str, report: dict, labels: list[str]) -> None:
    title, fn, note = CHARTS[key]
    st.subheader(title)
    st.caption(note)
    st.altair_chart(fn(report, labels, 520), width="content" if key == "confusion" else "stretch")


def chart_card(key: str, report: dict, labels: list[str]) -> None:
    title, fn, note = CHARTS[key]
    with st.container(border=True):
        head, btn = st.columns([5, 1], vertical_alignment="center")
        head.markdown(f"**{title}**")
        if btn.button("⤢ Expand", key=f"expand_{key}", help="Open in a large dialog", width="stretch"):
            expand(key, report, labels)
        st.caption(note)
        st.altair_chart(fn(report, labels, 300), width="content" if key == "confusion" else "stretch")


# ---------------------------------------------------------------- page
st.title("📊 Routing evaluation")
st.caption(
    "Score the supervisor's intent routing against labelled messages. "
    "Every message is checked once per intent → TP, FP, TN or FN."
)

with st.sidebar:
    st.subheader("Data")
    source = st.radio("Test set", ["Built-in (26 cases)", "Harder sample", "Upload a file"])
    st.download_button(
        "⬇ Sample file (.jsonl)",
        SAMPLE.read_bytes() if SAMPLE.exists() else b"",
        file_name="routing_cases_sample.jsonl",
        mime="application/json",
        width="stretch",
        help="Shows the upload format",
    )
    st.subheader("View")
    one_per_row = st.toggle("Wide view (one chart per row)", value=False)

with st.expander("📄 Upload format", expanded=source == "Upload a file"):
    st.markdown(
        "Allowed labels: `order_status`, `return_request`, `product_search`, `policy_question` "
        "(an empty list means *no intent*)."
    )
    left, right = st.columns(2)
    left.markdown("**JSONL** (one object per line) or a **JSON** array")
    left.code('{"message": "Where is ORD-1001?", "intents": ["order_status"]}', language="json")
    right.markdown("**CSV**: separate several intents with `;`")
    right.code('message,intents\n"Refund my damaged ORD-1002","order_status;return_request"', language="text")

cases: list[dict] | None = None
try:
    if source == "Upload a file":
        upload = st.file_uploader("Labelled cases", type=["jsonl", "json", "csv"])
        if upload is None:
            st.info("Upload a .jsonl, .json or .csv file to start, or pick another test set in the sidebar.")
            st.stop()
        cases = parse_upload(upload.name.lower(), upload.getvalue())
        if not cases:
            st.warning("The file has no rows.")
            st.stop()
    elif source == "Harder sample":
        cases = parse_upload("sample.jsonl", SAMPLE.read_bytes())
except (ValueError, json.JSONDecodeError, pd.errors.ParserError, UnicodeDecodeError) as exc:
    st.error(f"Could not read the file: {exc}")
    st.stop()

with st.spinner("Scoring..."):
    try:
        report = run_eval(json.dumps(cases or []))
    except ApiError as exc:
        st.error(str(exc))
        st.stop()

labels = st.multiselect("Intents", report["labels"], default=report["labels"])
if not labels:
    st.warning("Select at least one intent.")
    st.stop()

# ---- KPI cards
totals = {o: sum(report["per_label"][lb][o.lower()] for lb in labels) for o in OUTCOMES}
cards = st.columns(4)
for col, o in zip(cards, OUTCOMES, strict=True):
    with col.container(border=True):
        st.metric(o, f"{totals[o]:,}", help=OUTCOME_HELP[o])
        st.caption(OUTCOME_HELP[o].split(": ")[1])

tp, fp, tn, fn = (totals[o] for o in OUTCOMES)
precision = tp / (tp + fp) if tp + fp else 0.0
recall = tp / (tp + fn) if tp + fn else 0.0
f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
accuracy = (tp + tn) / (tp + fp + tn + fn) if tp + fp + tn + fn else 0.0
kpis = st.columns(5)
for col, (name, value, hint) in zip(
    kpis,
    [
        ("Exact match", report["exact_match"], "Cases where the full set of intents was right"),
        ("Label accuracy", accuracy, "(TP+TN) / all label decisions"),
        ("Precision", precision, "Micro: TP / (TP+FP) over the selected intents"),
        ("Recall", recall, "Micro: TP / (TP+FN) over the selected intents"),
        ("F1", f1, "Harmonic mean of precision and recall"),
    ],
    strict=True,
):
    with col.container(border=True):
        st.metric(name, f"{value:.1%}", help=hint)
st.caption(
    f"{report['cases']} cases · source: **{report['source']}** · classifier: **{report['classifier']}** "
    f"· macro-F1 (all intents) **{report['macro_f1']:.2f}**"
)

# ---- charts
order = list(CHARTS)
if one_per_row:
    for key in order:
        chart_card(key, report, labels)
else:
    for pair in (order[:2], order[2:]):
        for col, key in zip(st.columns(2), pair, strict=True):
            with col:
                chart_card(key, report, labels)

# ---- tables
metrics_tab, cases_tab = st.tabs(["Per-intent table", "Case results"])
with metrics_tab:
    table = pd.DataFrame(report["per_label"]).T.loc[labels]
    table = table[["tp", "fp", "tn", "fn", "support", "precision", "recall", "f1", "specificity", "accuracy"]]
    table.columns = [c.upper() if len(c) == 2 else c.title() for c in table.columns]
    st.dataframe(
        table.style.format({c: "{:.1%}" for c in ["Precision", "Recall", "F1", "Specificity", "Accuracy"]}),
        width="stretch",
    )
with cases_tab:
    results = pd.DataFrame(report["results"])
    sel = set(labels)
    results["expected"] = results["expected"].map(lambda xs: [x for x in xs if x in sel])
    results["predicted"] = results["predicted"].map(lambda xs: [x for x in xs if x in sel])
    results["correct"] = results["expected"].map(set) == results["predicted"].map(set)
    only_misses = st.toggle("Show misses only", value=bool((~results["correct"]).any()))
    shown = results[~results["correct"]] if only_misses else results
    st.dataframe(
        shown.assign(
            expected=shown["expected"].map(", ".join),
            predicted=shown["predicted"].map(", ".join),
            correct=shown["correct"].map({True: "✅ yes", False: "❌ no"}),
        ),
        hide_index=True,
        width="stretch",
        column_config={"message": st.column_config.TextColumn(width="large")},
    )
    st.caption(f"{len(shown)} of {len(results)} cases shown")
    d1, d2 = st.columns(2)
    d1.download_button(
        "⬇ Case results (.csv)",
        shown.assign(expected=shown["expected"].map(";".join), predicted=shown["predicted"].map(";".join))
        .to_csv(index=False)
        .encode(),
        file_name="routing_eval_cases.csv",
        mime="text/csv",
        width="stretch",
    )
    d2.download_button(
        "⬇ Full report (.json)",
        json.dumps(report, indent=2).encode(),
        file_name="routing_eval_report.json",
        mime="application/json",
        width="stretch",
    )
