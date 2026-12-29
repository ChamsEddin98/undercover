import json
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from sqlalchemy import update

from agent import main
from backend import db
from backend import main as backend_main
from backend.main import app

client = TestClient(app)

REPLY = "CLM-1001 | approve | $420.00 | why: covered by 3. Trip Delay | attention: none"


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


class BrokenModel(StubModel):
    """A chat model whose provider fails on every call."""

    calls: int = 0

    def _generate(self, *args, **kwargs):
        self.calls += 1
        raise ConnectionError("The provider timed out.")


def stub(*replies: AIMessage) -> StubModel:
    return StubModel(messages=iter(replies))


def calls(*tool_calls: tuple[str, dict]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": args, "id": f"{name}-{n}"}
            for n, (name, args) in enumerate(tool_calls)
        ],
    )


def decision(payout: float) -> dict:
    return {
        "decision": "approve",
        "payout": payout,
        "reason": "The delay is covered.",
        "policy_section": "3. Trip Delay",
    }


@pytest.fixture(autouse=True)
def test_backend(monkeypatch):
    monkeypatch.setattr(
        main,
        "backend",
        lambda token=None: TestClient(app, headers=main.lease_headers(token)),
    )
    monkeypatch.setattr(main, "RETRY_DELAY", 0)


def test_run_looks_up_decides_and_pays_a_claim():
    llm = stub(
        calls(("get_claim", {})),
        calls(("get_policy", {}), ("get_customer", {}), ("get_claim_facts", {})),
        calls(
            ("read_section", {"document": "wording", "number": 3}),
            ("read_section", {"document": "manual", "number": 10}),
        ),
        calls(("record_decision", decision(420))),
        calls(("pay_claim", {"amount": 420})),
        AIMessage(content=REPLY),
    )
    assert main.run(main.Lease("CLM-1001"), "thread-1", llm) == REPLY
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["state"] == "decided"
    assert claim["payment"]["amount"] == 420
    results = {
        step["name"]: step["content"]
        for step in claim["steps"]
        if step["kind"] == "tool_result"
    }
    assert "days_from_incident_to_claim" in results["get_claim_facts"]
    reads = [
        json.loads(step["content"])
        for step in claim["steps"]
        if step["kind"] == "tool_call" and step["name"] == "read_section"
    ]
    # Calls in one turn run at the same time, so they may arrive in either order.
    assert sorted(reads, key=lambda read: read["number"]) == [
        {"document": "wording", "number": 3},
        {"document": "manual", "number": 10},
    ]
    assert claim["steps"][-1]["content"] == REPLY


def test_the_agent_cannot_pay_over_the_limit():
    llm = stub(
        calls(("record_decision", decision(1500))),
        calls(("pay_claim", {"amount": 1500})),
        AIMessage(content="CLM-1001 | approve | $1,500.00 | why: x | attention: x"),
    )
    main.run(main.Lease("CLM-1001"), "thread-1", llm)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["state"] == "awaiting_signoff"
    assert claim["payment"] is None
    refusal = [s for s in claim["steps"] if s["name"] == "pay_claim"][-1]
    assert refusal["content"].startswith("Refused (403)")
    assert "sign-off" in refusal["content"]


def test_tools_are_bound_to_one_claim():
    lease = main.Lease("CLM-1001")
    lease.take()
    tools = {tool.name: tool for tool in main.tools_for(lease)}
    for tool in tools.values():
        assert "claim_id" not in tool.args
    assert "get_policy_wording" not in tools
    claim = tools["get_claim"].invoke({})
    assert '"story"' in claim
    assert '"content"' in claim
    assert '"steps"' not in claim
    assert "lease_token" not in claim
    assert '"POL-2001"' in tools["get_policy"].invoke({})
    assert '"CUS-3001"' in tools["get_customer"].invoke({})
    assert "filed_within_90_days" in tools["get_claim_facts"].invoke({})
    assert "Repeat claims" in tools["list_sections"].invoke({})
    section = tools["read_section"].invoke({"document": "manual", "number": 9})
    assert "third claim" in section
    missing = tools["read_section"].invoke({"document": "manual", "number": 99})
    assert missing.startswith("Refused (404)")


def test_the_system_prompt_is_the_same_for_every_claim():
    prompt = main.claim_prompt()
    assert prompt == main.claim_prompt()
    assert prompt.startswith("# UnderCover Agent: working a claim")
    assert "## 9. General exclusions" in prompt
    assert "## 12. Definitions" in prompt
    assert "## 5. Baggage" not in prompt
    assert "CLM-" not in prompt


def test_a_failing_provider_is_retried_then_the_run_fails():
    llm = BrokenModel(messages=iter([]))
    with pytest.raises(ConnectionError):
        main.run(main.Lease("CLM-1001"), "thread-1", llm)
    assert llm.calls == 1 + main.RETRIES


def test_an_agent_going_in_circles_is_stopped(monkeypatch):
    monkeypatch.setattr(main, "MODEL_CALL_LIMIT", 3)
    llm = stub(*[calls(("get_claim", {})) for _ in range(10)])
    with pytest.raises(ModelCallLimitExceededError):
        main.run(main.Lease("CLM-1001"), "thread-1", llm)


def test_waiting_claims():
    assert len(main.waiting_claims()) == 25


def test_the_agent_reads_no_files():
    for path in Path(main.__file__).parent.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "open(" not in source
        assert "data/" not in source
        assert "read_text" not in source


def test_the_default_model_keeps_to_its_providers(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = main.model()
    assert default.model_name == "deepseek/deepseek-v4.1-flash"
    assert default.reasoning_effort == "low"
    assert default.extra_body == {
        "provider": {"order": ["alibaba", "deepinfra/fp8"], "allow_fallbacks": False}
    }
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    chosen = main.model()
    assert chosen.model_name == "openrouter/free"
    assert chosen.extra_body is None
    assert chosen.reasoning_effort is None


def expire(claim_id: str) -> None:
    """Make a claim's lease run out, as if its worker went silent."""
    with db.engine().begin() as conn:
        conn.execute(
            update(db.claims)
            .where(db.claims.c.claim_id == claim_id)
            .values(lease_expires_at="2000-01-01T00:00:00+00:00")
        )


def test_the_lease_is_renewed_while_the_agent_works(monkeypatch):
    monkeypatch.setattr(main, "RENEW_SECONDS", 0.01)
    lease = main.Lease("CLM-1001")
    lease.take()
    expire("CLM-1001")
    with lease:
        time.sleep(0.2)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["lease_expires_at"] > backend_main.now()
    assert not lease.lost


def test_a_lease_taken_over_is_noticed(monkeypatch):
    monkeypatch.setattr(main, "RENEW_SECONDS", 0.01)
    lease = main.Lease("CLM-1001")
    lease.take()
    lease.call("POST", "/api/claims/CLM-1001/release", {"error": "x"})
    with lease:
        time.sleep(0.2)
    assert lease.lost


def test_a_renewal_that_cannot_reach_the_backend_is_tried_again(monkeypatch):
    monkeypatch.setattr(main, "RENEW_SECONDS", 0.01)
    lease = main.Lease("CLM-1001")
    lease.take()
    tries = []

    def unreachable(*args, **kwargs):
        tries.append(1)
        raise httpx.ConnectError("down")

    monkeypatch.setattr(lease, "call", unreachable)
    with lease:
        time.sleep(0.2)
    assert len(tries) > 1
    assert not lease.lost
