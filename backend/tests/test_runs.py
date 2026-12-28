from fastapi.testclient import TestClient

from backend import events, reset
from backend.main import app

client = TestClient(app)

CLAIM = "/api/claims/CLM-1001"


def todo(claim_id: str, status: str = "todo") -> dict:
    return {"claim_id": claim_id, "text": f"Decide {claim_id}", "status": status}


def release(claim: str = CLAIM):
    return client.post(f"{claim}/release", json={"error": "The model timed out."})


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


def test_a_new_run_stops_the_old_one_and_frees_its_claims():
    old = client.post("/api/runs", json={"cap": 5}).json()
    client.put(
        f"/api/runs/{old['run_id']}/todos",
        json={"items": [todo("CLM-1001", "in_progress"), todo("CLM-1002")]},
    )
    client.post(f"{CLAIM}/start")
    client.post("/api/claims/CLM-1003/start")

    new = client.post("/api/runs", json={"cap": 5}).json()

    assert new["run_id"] != old["run_id"]
    assert client.get("/api/runs/current").json()["run_id"] == new["run_id"]
    claim = client.get(CLAIM).json()
    assert (claim["state"], claim["attempts"]) == ("waiting", 1)
    assert claim["steps"][-1]["kind"] == "error"
    # Not on the old run's list, so not the old run's claim.
    assert client.get("/api/claims/CLM-1003").json()["state"] == "in_progress"
    stopped = [e.data for e in events.bus.since(0) or [] if e.type == "run_updated"]
    assert any(
        r["run_id"] == old["run_id"] and r["state"] == "stopped" for r in stopped
    )


def test_a_failed_claim_goes_back_then_is_left_for_a_handler():
    client.post(f"{CLAIM}/start")
    claim = release().json()
    assert (claim["state"], claim["attempts"]) == ("waiting", 1)
    error = claim["steps"][-1]
    assert (error["kind"], error["content"]) == ("error", "The model timed out.")

    client.post(f"{CLAIM}/start")
    claim = release().json()
    assert (claim["state"], claim["attempts"]) == ("needs_handler", 2)
    assert client.post(f"{CLAIM}/start").status_code == 409


def test_a_decided_or_waiting_claim_is_not_released():
    assert release().status_code == 409
    client.post(f"{CLAIM}/start")
    client.post(
        f"{CLAIM}/decision",
        json={
            "decision": "approve",
            "payout": 420,
            "reason": "Covered.",
            "policy_section": "3. Trip Delay",
        },
    )
    assert release().status_code == 409
    claim = client.get(CLAIM).json()
    assert (claim["state"], claim["decision"], claim["attempts"]) == (
        "in_progress",
        "approve",
        0,
    )


def test_reset_clears_runs_and_attempts():
    client.post("/api/runs", json={"cap": 5})
    client.post(f"{CLAIM}/start")
    release()
    reset.main()
    assert client.get("/api/runs/current").status_code == 404
    assert client.get(CLAIM).json()["attempts"] == 0
