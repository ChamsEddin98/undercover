import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import db, events, main
from backend.main import app

client = TestClient(app)

CLAIM = "/api/claims/CLM-1001"
# The lease token a claim gets the first time it is taken.
LEASE = {"Lease-Token": "1"}


def decide(decision: str, payout: float, claim: str = CLAIM):
    return client.post(
        f"{claim}/decision",
        json={
            "decision": decision,
            "payout": payout,
            "reason": "The delay is covered under Trip Delay.",
            "policy_section": "3. Trip Delay",
        },
        headers=LEASE,
    )


def pay(amount: float, claim: str = CLAIM):
    return client.post(f"{claim}/payment", json={"amount": amount}, headers=LEASE)


@pytest.fixture
def started():
    assert client.post(f"{CLAIM}/start").json()["state"] == "in_progress"


def test_start_only_a_waiting_claim(started):
    assert client.post(f"{CLAIM}/start").status_code == 409


def test_steps_are_kept_in_order(started):
    for name in ["get_claim", "get_policy"]:
        response = client.post(
            f"{CLAIM}/steps",
            json={"kind": "tool_call", "name": name, "content": "{}"},
            headers=LEASE,
        )
        assert response.status_code == 200
    steps = client.get(CLAIM).json()["steps"]
    assert [step["name"] for step in steps] == ["get_claim", "get_policy"]


def test_step_on_unknown_claim():
    response = client.post(
        "/api/claims/CLM-0000/steps",
        json={"kind": "message", "name": "agent", "content": "hi"},
        headers=LEASE,
    )
    assert response.status_code == 404


@pytest.mark.usefixtures("started")
@pytest.mark.parametrize("decision", ["decline", "refer"])
def test_decline_or_refer_is_decided(decision):
    claim = decide(decision, 0).json()
    assert claim["state"] == "decided"
    assert claim["decision"] == decision
    assert claim["policy_section"] == "3. Trip Delay"


def test_approve_and_pay_within_the_limit(started):
    assert decide("approve", 420).json()["state"] == "in_progress"
    claim = pay(420).json()
    assert claim["state"] == "decided"
    assert claim["payment"]["amount"] == 420
    assert claim["payment"]["signed_off_by"] is None


def test_payment_over_the_limit_waits_for_sign_off(started):
    assert decide("approve", 1200.5).json()["state"] == "awaiting_signoff"
    response = pay(1200.5)
    assert response.status_code == 403
    assert "sign-off" in response.json()["detail"]
    claim = client.get(CLAIM).json()
    assert claim["state"] == "awaiting_signoff"
    assert claim["payment"] is None


def test_sign_off_releases_the_payment(started):
    decide("approve", 1200.5)
    claim = client.post(f"{CLAIM}/sign-off", json={"handler_id": "HND-01"}).json()
    assert claim["state"] == "decided"
    assert claim["payment"]["amount"] == 1200.5
    assert claim["payment"]["signed_off_by"] == "Dana Whitfield"
    assert pay(1200.5).status_code == 409


def test_sign_off_needs_a_claim_waiting_and_a_known_handler(started):
    assert (
        client.post(f"{CLAIM}/sign-off", json={"handler_id": "HND-01"}).status_code
        == 409
    )
    decide("approve", 1500)
    assert (
        client.post(f"{CLAIM}/sign-off", json={"handler_id": "HND-99"}).status_code
        == 404
    )


def test_sign_off_needs_a_handler_with_authority(started):
    decide("approve", 1500)
    with db.engine().begin() as conn:
        conn.execute(db.handlers.update().values(can_approve_over_limit=False))
    response = client.post(f"{CLAIM}/sign-off", json={"handler_id": "HND-02"})
    assert response.status_code == 403


def test_payments_that_are_refused(started):
    assert pay(100).status_code == 409
    decide("approve", 420)
    assert pay(400).status_code == 409
    assert pay(420).status_code == 200
    assert pay(420).status_code == 409


def test_paying_a_decline_is_refused(started):
    decide("decline", 0)
    assert pay(420).status_code == 409


def test_decisions_that_are_refused(started):
    assert decide("decline", 100).status_code == 422
    assert decide("approve", 0).status_code == 422
    assert decide("maybe", 0).status_code == 422
    response = client.post(
        f"{CLAIM}/decision",
        json={"decision": "refer", "payout": 0, "reason": "", "policy_section": "3"},
        headers=LEASE,
    )
    assert response.status_code == 422
    assert decide("refer", 0).status_code == 200
    assert decide("approve", 420).status_code == 409


def test_decision_needs_a_claim_in_progress():
    assert decide("approve", 420).status_code == 409


def test_changes_are_published_in_order(started):
    client.post(
        f"{CLAIM}/steps",
        json={"kind": "message", "name": "agent", "content": "x"},
        headers=LEASE,
    )
    decide("approve", 420)
    pay(420)
    published = events.bus.since(0)
    assert published is not None
    assert [(e.type, e.data.get("state")) for e in published] == [
        ("claim_updated", "in_progress"),
        ("step_added", None),
        ("claim_updated", "in_progress"),
        ("claim_updated", "decided"),
    ]
    assert [e.id for e in published] == [1, 2, 3, 4]
    assert published[1].data["claim_id"] == "CLM-1001"


def test_a_stale_state_change_is_refused(started):
    with db.engine().begin() as conn, pytest.raises(HTTPException) as refused:
        main.move(conn, "CLM-1001", "waiting", state="in_progress")
    assert refused.value.status_code == 409
    decide("approve", 420)
    with db.engine().begin() as conn, pytest.raises(HTTPException):
        main.move(
            conn,
            "CLM-1001",
            "in_progress",
            db.claims.c.decision.is_(None),
            decision="decline",
        )
