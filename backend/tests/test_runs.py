from fastapi.testclient import TestClient
from sqlalchemy import update

from backend import db, events, main, reset
from backend.main import app

client = TestClient(app)

CLAIM = "/api/claims/CLM-1001"


def todo(claim_id: str, status: str = "todo") -> dict:
    return {"claim_id": claim_id, "text": f"Decide {claim_id}", "status": status}


def start(claim: str = CLAIM) -> dict[str, str]:
    """Take a claim, and return the header with its lease token."""
    token = client.post(f"{claim}/start").json()["lease_token"]
    return {"Lease-Token": str(token)}


def release(lease: dict[str, str], claim: str = CLAIM):
    return client.post(
        f"{claim}/release", json={"error": "The model timed out."}, headers=lease
    )


def test_no_run_yet():
    assert client.get("/api/runs/current").status_code == 404


def test_a_run_keeps_its_to_do_list():
    run = client.post("/api/runs", json={"cap": 5}).json()
    assert (run["cap"], run["state"], run["todos"]) == (5, "running", [])
    items = [todo("CLM-1002"), todo("CLM-1001", "in_progress")]
    response = client.put(f"/api/runs/{run['run_id']}/todos", json={"items": items})
    assert response.json()["todos"] == items
    assert client.get("/api/runs/current").json()["todos"] == items
    published = events.bus.since(0)
    assert published is not None
    assert [e.type for e in published] == ["run_updated", "run_updated"]


def test_a_to_do_item_needs_a_known_status():
    run = client.post("/api/runs", json={"cap": 5}).json()
    response = client.put(
        f"/api/runs/{run['run_id']}/todos", json={"items": [todo("CLM-1001", "later")]}
    )
    assert response.status_code == 422


def test_a_cap_below_one_is_refused():
    assert client.post("/api/runs", json={"cap": 0}).status_code == 422


def test_finish_a_run():
    run = client.post("/api/runs", json={"cap": 5}).json()
    path = f"/api/runs/{run['run_id']}"
    finished = client.post(f"{path}/finish", json={"summary": "Five decided."}).json()
    assert (finished["state"], finished["summary"]) == ("finished", "Five decided.")
    assert finished["finished_at"]
    assert client.post(f"{path}/finish", json={"summary": "Again"}).status_code == 409
    assert client.put(f"{path}/todos", json={"items": []}).status_code == 409
    assert client.put("/api/runs/99/todos", json={"items": []}).status_code == 404


def expire(claim_id: str) -> None:
    """Make a claim's lease run out, as if its worker went silent."""
    with db.engine().begin() as conn:
        conn.execute(
            update(db.claims)
            .where(db.claims.c.claim_id == claim_id)
            .values(lease_expires_at="2000-01-01T00:00:00+00:00")
        )


def test_a_new_run_stops_the_old_one_and_frees_only_silent_claims():
    old = client.post("/api/runs", json={"cap": 5}).json()
    start()
    start("/api/claims/CLM-1003")
    expire("CLM-1001")

    new = client.post("/api/runs", json={"cap": 5}).json()

    assert new["run_id"] != old["run_id"]
    assert client.get("/api/runs/current").json()["run_id"] == new["run_id"]
    claim = client.get(CLAIM).json()
    assert (claim["state"], claim["attempts"]) == ("waiting", 1)
    assert claim["steps"][-1]["kind"] == "error"
    # Its lease is current, so a worker is alive on it: left alone.
    assert client.get("/api/claims/CLM-1003").json()["state"] == "in_progress"
    stopped = [e.data for e in events.bus.since(0) or [] if e.type == "run_updated"]
    assert any(
        r["run_id"] == old["run_id"] and r["state"] == "stopped" for r in stopped
    )


def test_a_failed_claim_goes_back_then_is_left_for_a_handler():
    claim = release(start()).json()
    assert (claim["state"], claim["attempts"]) == ("waiting", 1)
    error = claim["steps"][-1]
    assert (error["kind"], error["content"]) == ("error", "The model timed out.")

    claim = release(start()).json()
    assert (claim["state"], claim["attempts"]) == ("needs_handler", 2)
    assert client.post(f"{CLAIM}/start").status_code == 409


def test_a_decided_or_waiting_claim_is_not_released():
    assert release({"Lease-Token": "0"}).status_code == 409
    lease = start()
    client.post(
        f"{CLAIM}/decision",
        json={
            "decision": "approve",
            "payout": 420,
            "reason": "Covered.",
            "policy_section": "3. Trip Delay",
        },
        headers=lease,
    )
    assert release(lease).status_code == 409
    claim = client.get(CLAIM).json()
    assert (claim["state"], claim["decision"], claim["attempts"]) == (
        "in_progress",
        "approve",
        0,
    )


def test_each_take_gets_a_new_token_and_a_lease():
    first = client.post(f"{CLAIM}/start").json()
    assert first["lease_token"] == 1
    assert first["lease_expires_at"] > main.now()
    release({"Lease-Token": "1"})
    claim = client.get(CLAIM).json()
    assert (claim["lease_token"], claim["lease_expires_at"]) == (2, None)
    assert client.post(f"{CLAIM}/start").json()["lease_token"] == 3


def test_a_late_worker_is_refused_everywhere():
    """The bug the lease fixes: a slow worker taken over can't write again."""
    slow = start()
    expire("CLM-1001")
    client.post("/api/runs", json={"cap": 5})
    fresh = start()
    assert fresh != slow

    step = {"kind": "message", "name": "agent", "content": "late"}
    decision = {
        "decision": "approve",
        "payout": 420,
        "reason": "Covered.",
        "policy_section": "3. Trip Delay",
    }
    late = [
        client.post(f"{CLAIM}/steps", json=step, headers=slow),
        client.post(f"{CLAIM}/decision", json=decision, headers=slow),
        client.post(f"{CLAIM}/payment", json={"amount": 420}, headers=slow),
        client.post(f"{CLAIM}/lease", headers=slow),
        release(slow),
    ]
    assert [r.status_code for r in late] == [409] * 5
    assert "no longer current" in late[0].json()["detail"]

    assert (
        client.post(f"{CLAIM}/decision", json=decision, headers=fresh).status_code
        == 200
    )
    claim = client.get(CLAIM).json()
    assert claim["decision"] == "approve"
    assert "late" not in [s["content"] for s in claim["steps"]]


def test_a_claim_never_taken_has_no_lease_to_hold():
    step = {"kind": "message", "name": "agent", "content": "x"}
    refused = client.post(f"{CLAIM}/steps", json=step, headers={"Lease-Token": "0"})
    assert refused.status_code == 409
    assert client.get(CLAIM).json()["steps"] == []


def test_a_write_needs_a_token():
    client.post(f"{CLAIM}/start")
    step = {"kind": "message", "name": "agent", "content": "x"}
    assert client.post(f"{CLAIM}/steps", json=step).status_code == 422


def test_renewing_moves_the_lease_on():
    lease = start()
    expire("CLM-1001")
    renewed = client.post(f"{CLAIM}/lease", headers=lease).json()
    assert renewed["lease_expires_at"] > main.now()
    client.post("/api/runs", json={"cap": 5})
    assert client.get(CLAIM).json()["state"] == "in_progress"
    assert client.post("/api/claims/CLM-0000/lease", headers=lease).status_code == 404


def test_reset_clears_runs_and_attempts():
    client.post("/api/runs", json={"cap": 5})
    release(start())
    reset.main()
    assert client.get("/api/runs/current").status_code == 404
    assert client.get(CLAIM).json()["attempts"] == 0
