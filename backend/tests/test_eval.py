from app.agents.intent import classify_with_rules
from app.core.config import Settings
from app.schemas.intent import IntentResult
from app.services.routing_eval import evaluate, load_default_cases
from tests.test_api import H, client  # noqa: F401  (fixture)


def _fixed(*intents):
    return lambda _msg: IntentResult(intents=list(intents))


def test_confusion_counts_are_one_vs_rest():
    cases = [
        {"message": "a", "intents": ["order_status"]},  # predicted order_status -> TP
        {"message": "b", "intents": ["return_request"]},  # order FP, return FN
        {"message": "c", "intents": []},  # order FP
    ]
    r = evaluate(cases, _fixed("order_status"))
    order, ret, prod = (
        r["per_label"][k] for k in ("order_status", "return_request", "product_search")
    )
    assert (order["tp"], order["fp"], order["tn"], order["fn"]) == (1, 2, 0, 0)
    assert (ret["tp"], ret["fp"], ret["tn"], ret["fn"]) == (0, 0, 2, 1)
    assert (prod["tp"], prod["fp"], prod["tn"], prod["fn"]) == (0, 0, 3, 0)
    # every case contributes exactly one count per label
    m = r["micro"]
    assert m["tp"] + m["fp"] + m["tn"] + m["fn"] == len(cases) * len(r["labels"])
    assert r["exact_match"] == 1 / 3
    assert r["matrix"]["none"]["order_status"] == 1


def test_builtin_set_scores_perfectly_after_order_id_fix():
    r = evaluate(load_default_cases(), classify_with_rules)
    assert r["exact_match"] == 1.0 and r["macro_f1"] == 1.0


def test_order_id_with_lookup_verb_routes_to_order_agent():
    intents = classify_with_rules("Check ORD-1001 and tell me if I can get a refund").intents
    assert [i.value for i in intents] == ["order_status", "return_request"]
    # a plain action on an order id must not add an order lookup
    intents = classify_with_rules("Please start the return for ORD-1004").intents
    assert [i.value for i in intents] == ["return_request"]


def test_render_style_database_url_gets_psycopg_driver():
    assert Settings(database_url="postgres://u:p@h:5432/d").database_url.startswith(
        "postgresql+psycopg://"
    )
    assert (
        Settings(database_url="postgresql://u:p@h/d").database_url == "postgresql+psycopg://u:p@h/d"
    )
    assert Settings(database_url="sqlite://").database_url == "sqlite://"


def test_eval_endpoint_builtin_and_upload(client):  # noqa: F811
    assert client.post("/v1/eval/routing", json={}).status_code == 401
    r = client.post("/v1/eval/routing", json={}, headers=H).json()
    assert r["source"] == "built-in" and r["cases"] == len(load_default_cases())

    body = {"cases": [{"message": "Where is ORD-1001?", "intents": ["order_status"]}]}
    r = client.post("/v1/eval/routing", json=body, headers=H).json()
    assert r["source"] == "upload" and r["per_label"]["order_status"]["tp"] == 1

    bad = {"cases": [{"message": "x", "intents": ["not_an_intent"]}]}
    assert client.post("/v1/eval/routing", json=bad, headers=H).status_code == 422
    assert len(client.get("/v1/eval/routing/cases", headers=H).json()) > 0
