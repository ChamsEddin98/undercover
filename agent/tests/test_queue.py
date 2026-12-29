from collections import Counter

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent import __main__ as cli
from agent import main, queue_agent
from agent.tests.test_agent import BrokenModel, StubModel, calls, expire, stub
from backend.main import app

client = TestClient(app)

DECLINE = {
    "decision": "decline",
    "payout": 0,
    "reason": "Not covered.",
    "policy_section": "9. General exclusions",
}


@pytest.fixture(autouse=True)
def test_backend(monkeypatch):
    monkeypatch.setattr(
        main,
        "backend",
        lambda token=None: TestClient(app, headers=main.lease_headers(token)),
    )
    monkeypatch.setattr(main, "RETRY_DELAY", 0)


def declines(claim_id: str):
    """A claim agent that declines its claim."""
    return stub(
        calls(("record_decision", DECLINE)),
        AIMessage(f"{claim_id} | decline | $0.00 | why: excluded | attention: none"),
    )


def failing(*claim_ids: str, times: int = 99):
    """Claim agents that fail on the named claims, the first times they are worked."""
    worked: Counter[str] = Counter()

    def claim_models(claim_id: str):
        worked[claim_id] += 1
        if claim_id in claim_ids and worked[claim_id] <= times:
            return BrokenModel(messages=iter([]))
        return declines(claim_id)

    return claim_models


def work(*claim_ids: str):
    return calls(*[("work_claim", {"claim_id": claim_id}) for claim_id in claim_ids])


def todos(*claim_ids: str):
    items = [
        {"claim_id": claim_id, "text": f"Decide {claim_id}", "status": "todo"}
        for claim_id in claim_ids
    ]
    return calls(("write_todos", {"items": items}))


def finish(summary: str = "Claims declined."):
    return calls(("finish_run", {"summary": summary}))


def state(claim_id: str) -> str:
    return client.get(f"/api/claims/{claim_id}").json()["state"]


def states() -> Counter[str]:
    return Counter(claim["state"] for claim in client.get("/api/claims").json())


def test_a_run_keeps_its_to_do_list_and_works_its_claims():
    llm = stub(
        calls(("list_waiting_claims", {})),
        todos("CLM-1001", "CLM-1002"),
        work("CLM-1001", "CLM-1002"),
        finish("Two claims declined."),
        AIMessage("Done."),
    )
    summary = queue_agent.run_queue(2, llm, declines)
    assert summary == "Two claims declined."
    run = client.get("/api/runs/current").json()
    assert run["state"] == "finished"
    assert [(t["claim_id"], t["status"]) for t in run["todos"]] == [
        ("CLM-1001", "done"),
        ("CLM-1002", "done"),
    ]
    assert states() == Counter({"decided": 2, "waiting": 23})


def test_the_cap_leaves_the_rest_waiting():
    queue_run = queue_agent.QueueRun(2)
    assert len(queue_run.waiting()) == 2
    llm = stub(
        work("CLM-1001"), work("CLM-1002"), work("CLM-1003"), finish(), AIMessage(".")
    )
    queue_agent.run_queue(2, llm, declines)
    assert state("CLM-1003") == "waiting"
    assert states() == Counter({"decided": 2, "waiting": 23})


def test_a_failed_claim_goes_back_and_does_not_stop_the_run():
    llm = stub(
        work("CLM-1001"),
        work("CLM-1002"),
        work("CLM-1001"),
        finish(),
        AIMessage("Done."),
    )
    queue_agent.run_queue(2, llm, failing("CLM-1001", times=1))
    first = client.get("/api/claims/CLM-1001").json()
    assert (first["state"], first["attempts"]) == ("decided", 1)
    assert any(step["kind"] == "error" for step in first["steps"])
    assert state("CLM-1002") == "decided"


def test_a_claim_that_fails_twice_is_left_for_a_handler():
    llm = stub(
        todos("CLM-1001"),
        work("CLM-1001"),
        work("CLM-1001"),
        finish(),
        AIMessage("Done."),
    )
    queue_agent.run_queue(1, llm, failing("CLM-1001"))
    assert state("CLM-1001") == "needs_handler"
    run = client.get("/api/runs/current").json()
    assert run["todos"][0]["status"] == "left_for_handler"


def test_a_failure_is_reported_in_the_reply():
    reply = queue_agent.work("CLM-1001", BrokenModel(messages=iter([])))
    assert reply.startswith("CLM-1001 | failed: ConnectionError")
    assert reply.endswith("| back in the queue")
    again = queue_agent.work("CLM-1001", BrokenModel(messages=iter([])))
    assert again.endswith("| left for a handler")


def test_the_agent_is_sent_back_for_missed_claims():
    llm = stub(
        work("CLM-1001"),
        AIMessage("I am done."),
        work("CLM-1002"),
        finish(),
        AIMessage("Done."),
    )
    queue_agent.run_queue(2, llm, declines)
    assert (state("CLM-1001"), state("CLM-1002")) == ("decided", "decided")
    assert client.get("/api/runs/current").json()["state"] == "finished"


def test_a_run_without_a_summary_is_finished_by_code():
    llm = stub(work("CLM-1001"), *[AIMessage("All done.") for _ in range(4)])
    assert queue_agent.run_queue(1, llm, declines) == "All done."
    assert client.get("/api/runs/current").json()["state"] == "finished"


def test_an_unpaid_approval_within_the_limit_is_paid_once():
    approve = {**DECLINE, "decision": "approve", "payout": 420}
    llm = stub(calls(("record_decision", approve)))
    reply = queue_agent.work("CLM-1001", llm)
    assert "failed after deciding" in reply
    claim = client.get("/api/claims/CLM-1001").json()
    assert (claim["state"], claim["payment"]["amount"]) == ("decided", 420)


def test_a_claim_that_is_not_waiting_is_refused():
    client.post("/api/claims/CLM-1001/start")
    queue_run = queue_agent.QueueRun(5)
    assert queue_run.take("CLM-1001") == "CLM-1001 is in_progress, not waiting"


def test_the_model_cannot_change_the_status_of_a_claim_it_worked():
    approve = {**DECLINE, "decision": "approve", "payout": 1500}

    def approves(claim_id: str):
        return stub(
            calls(("record_decision", approve)),
            AIMessage(f"{claim_id} | approve | $1,500.00 | why: x | attention: x"),
        )

    marked = [
        {"claim_id": "CLM-1003", "text": "Sign-off", "status": "left_for_handler"}
    ]
    llm = stub(
        work("CLM-1003"),
        calls(("write_todos", {"items": marked})),
        finish(),
        AIMessage("Done."),
    )
    queue_agent.run_queue(1, llm, approves)
    assert state("CLM-1003") == "awaiting_signoff"
    todo = client.get("/api/runs/current").json()["todos"][0]
    assert (todo["text"], todo["status"]) == ("Sign-off", "done")


def test_the_same_claim_twice_in_one_turn_is_worked_once():
    llm = stub(work("CLM-1001", "CLM-1001"), finish(), AIMessage("Done."))
    queue_agent.run_queue(1, llm, declines)
    claim = client.get("/api/claims/CLM-1001").json()
    assert (claim["state"], claim["attempts"]) == ("decided", 0)
    assert not any(step["kind"] == "error" for step in claim["steps"])
    run = client.get("/api/runs/current").json()
    assert [(t["claim_id"], t["status"]) for t in run["todos"]] == [
        ("CLM-1001", "done")
    ]


def test_a_claim_someone_else_started_is_left_alone():
    client.post("/api/claims/CLM-1001/start")
    reply = queue_agent.work("CLM-1001", declines("CLM-1001"))
    assert reply.startswith("Refused: CLM-1001 is in_progress")
    claim = client.get("/api/claims/CLM-1001").json()
    assert (claim["state"], claim["attempts"], claim["steps"]) == (
        "in_progress",
        0,
        [],
    )


def test_an_unknown_claim_is_refused():
    queue_run = queue_agent.QueueRun(5)
    refused = queue_run.take("CLM-0000")
    assert refused is not None
    assert refused.startswith("Refused (404)")


def test_the_command_line(monkeypatch, capsys):
    worked, runs = [], []
    monkeypatch.setattr(queue_agent, "work", worked.append)
    monkeypatch.setattr(queue_agent, "run_queue", runs.append)
    cli.main(["CLM-1005"])
    cli.main(["--cap", "5"])
    cli.main([])
    assert worked == ["CLM-1005"]
    assert runs == [5, 25]
    assert "CLM-1005: working" in capsys.readouterr().out


def test_a_worker_whose_claim_was_taken_over_stops_and_touches_nothing():
    """A slow worker loses its lease: its writes are refused, and it says so."""
    taken = []

    class TakenOver(StubModel):
        def _generate(self, *args, **kwargs):
            if not taken:
                # While the model thinks, the lease runs out and another run takes it.
                expire("CLM-1001")
                client.post("/api/runs", json={"cap": 1})
                taken.append(client.post("/api/claims/CLM-1001/start").json())
            return super()._generate(*args, **kwargs)

    llm = TakenOver(messages=iter([calls(("record_decision", DECLINE))]))
    reply = queue_agent.work("CLM-1001", llm)
    assert reply.startswith("CLM-1001 | failed:")
    assert reply.endswith("| another worker holds it now")
    claim = client.get("/api/claims/CLM-1001").json()
    assert (claim["state"], claim["decision"]) == ("in_progress", None)
    assert claim["lease_token"] == taken[0]["lease_token"]
    assert [s["kind"] for s in claim["steps"]] == ["error"]


def test_a_failure_before_the_claim_is_taken_leaves_it_waiting(monkeypatch):
    def unreachable():
        raise ConnectionError("The backend is down.")

    monkeypatch.setattr(main, "claim_prompt", unreachable)
    reply = queue_agent.work("CLM-1001", declines("CLM-1001"))
    assert reply == (
        "CLM-1001 | failed before starting: ConnectionError: The backend is down. "
        "| still waiting"
    )
    assert state("CLM-1001") == "waiting"
