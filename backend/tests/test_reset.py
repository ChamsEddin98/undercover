from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from backend import db, reset
from backend.main import app

client = TestClient(app)


def test_reset_puts_every_claim_back_in_the_queue(capsys):
    claim = "/api/claims/CLM-1001"
    client.post(f"{claim}/start")
    client.post(
        f"{claim}/steps",
        json={"kind": "message", "name": "agent", "content": "Hi"},
        headers={"Lease-Token": "1"},
    )
    assert client.get(claim).json()["state"] == "in_progress"

    reset.main()

    after = client.get(claim).json()
    assert (after["state"], after["steps"]) == ("waiting", [])
    assert {row["state"] for row in client.get("/api/claims").json()} == {"waiting"}
    assert "every claim is back in the queue" in capsys.readouterr().out


def test_a_new_database_is_seeded_once_when_requests_come_together():
    with ThreadPoolExecutor(max_workers=8) as pool:
        engines = set(pool.map(lambda _: db.engine(), range(16)))
    assert len(engines) == 1
    assert len(client.get("/api/claims").json()) == 25
