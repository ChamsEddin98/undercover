import inspect

from fastapi.testclient import TestClient

from backend import db
from backend.main import app

client = TestClient(app)


def test_seed_fills_the_queue():
    claims = client.get("/api/claims").json()
    assert len(claims) == 25
    assert {claim["state"] for claim in claims} == {"waiting"}
    assert set(claims[0]) == {
        "claim_id",
        "claim_type",
        "summary",
        "amount_claimed",
        "submitted_on",
        "state",
        "decision",
        "payout",
    }


def test_seed_holds_only_the_queue():
    ids = {claim["claim_id"] for claim in client.get("/api/claims").json()}
    assert ids == {claim["claim_id"] for claim in db.read_json("claims.json")}
    assert "CLM-1901" not in ids
    assert client.get("/api/claims/CLM-1901").status_code == 404


def test_seed_loads_the_records():
    assert len(client.get("/api/handlers").json()) == 3
    with db.engine().connect() as conn:
        for table, name in [
            (db.policies, "policies.json"),
            (db.customers, "customers.json"),
        ]:
            count = len(conn.execute(table.select()).all())
            assert count == len(db.read_json(name))


def test_get_claim():
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["story"].startswith("My flight home from Rome")
    assert len(claim["items"]) == 3
    assert claim["documents"][0]["type"] == "carrier_report"
    assert claim["steps"] == []
    assert claim["payment"] is None


def test_get_policy_with_its_plan():
    policy = client.get("/api/policies/POL-2001").json()
    assert policy["plan"] == "premium"
    assert policy["plan_details"]["per_item_limit"] == 300.0
    assert policy["plan_details"]["deductible_applies_to"] == [
        "baggage",
        "emergency_medical",
    ]
    assert policy["add_on_details"] == []


def test_get_policy_with_add_ons():
    policy = next(p for p in db.read_json("policies.json") if p["add_ons"])
    response = client.get(f"/api/policies/{policy['policy_id']}").json()
    assert [a["add_on"] for a in response["add_on_details"]] == policy["add_ons"]


def test_get_customer_with_history():
    customer = client.get("/api/customers/CUS-3001").json()
    assert customer["previous_claims"][0]["claim_id"] == "CLM-0412"


def test_documents():
    assert "Policy Wording" in client.get("/api/policy-wording").json()["text"]
    assert "UnderCover Agent" in client.get("/api/instructions").json()["claim"]


def test_unknown_ids():
    for path in [
        "/api/claims/CLM-0000",
        "/api/policies/POL-0000",
        "/api/customers/CUS-0000",
    ]:
        assert client.get(path).status_code == 404


def test_database_survives_a_restart():
    client.get("/api/claims")
    db.reset()
    assert len(client.get("/api/claims").json()) == 25


def test_operations_follow_the_api_rules():
    schema = client.get("/openapi.json").json()
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            assert operation["operationId"], (method, path)
            assert operation["summary"], (method, path)
            assert operation.get("description"), (method, path)
            for parameter in operation.get("parameters", []):
                assert parameter["required"], (method, path, parameter["name"])


def test_routes_have_one_line_docstrings():
    for route in app.routes:
        endpoint = getattr(route, "endpoint", None)
        if endpoint and endpoint.__module__ == "backend.main":
            doc = inspect.getdoc(endpoint)
            assert doc
            assert "\n" not in doc
