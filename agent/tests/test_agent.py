import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agent import __main__ as cli
from agent import main
from backend.main import app

client = TestClient(app)


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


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
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))


def test_run_decides_and_pays_a_claim():
    llm = stub(
        calls(("get_claim", {})),
        calls(
            ("get_policy", {}),
            ("get_customer", {}),
            ("get_policy_wording", {}),
        ),
        calls(("record_decision", decision(420))),
        calls(("pay_claim", {"amount": 420})),
        AIMessage(content="Approved, $420.00."),
    )
    assert main.run("CLM-1001", "thread-1", llm) == "Approved, $420.00."
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["state"] == "decided"
    assert claim["payment"]["amount"] == 420
    steps = [(step["kind"], step["name"]) for step in claim["steps"]]
    assert steps[:2] == [("tool_call", "get_claim"), ("tool_result", "get_claim")]
    assert ("tool_result", "get_policy_wording") in steps
    assert steps[-1] == ("message", "agent")
    assert claim["steps"][-1]["content"] == "Approved, $420.00."
    pay_call = next(s for s in claim["steps"] if s["name"] == "pay_claim")
    assert json.loads(pay_call["content"]) == {"amount": 420}


def test_the_agent_cannot_pay_over_the_limit():
    llm = stub(
        calls(("record_decision", decision(1500))),
        calls(("pay_claim", {"amount": 1500})),
        AIMessage(content="Approved, $1,500.00, waiting for sign-off."),
    )
    main.run("CLM-1001", "thread-1", llm)
    claim = client.get("/api/claims/CLM-1001").json()
    assert claim["state"] == "awaiting_signoff"
    assert claim["payment"] is None
    refusal = [s for s in claim["steps"] if s["name"] == "pay_claim"][-1]
    assert refusal["content"].startswith("Refused (403)")
    assert "sign-off" in refusal["content"]


def test_tools_are_bound_to_one_claim():
    tools = {tool.name: tool for tool in main.tools_for("CLM-1001")}
    for tool in tools.values():
        assert "claim_id" not in tool.args
    claim = tools["get_claim"].invoke({})
    assert '"story"' in claim
    assert '"steps"' not in claim
    assert '"POL-2001"' in tools["get_policy"].invoke({})
    assert '"CUS-3001"' in tools["get_customer"].invoke({})


def test_waiting_claims():
    assert len(main.waiting_claims()) == 25


def test_command_line_works_named_or_waiting_claims(monkeypatch, capsys):
    worked = []
    monkeypatch.setattr(cli, "run", lambda claim_id, thread_id: worked.append(claim_id))
    cli.main(["CLM-1002"])
    cli.main([])
    assert worked[0] == "CLM-1002"
    assert len(worked) == 26
    assert "CLM-1002: working" in capsys.readouterr().out


def test_the_agent_reads_no_files():
    for path in Path(main.__file__).parent.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "open(" not in source
        assert "data/" not in source
        assert "read_text" not in source


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "openai/gpt-6-luna"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"
