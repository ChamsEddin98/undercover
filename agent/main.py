"""The UnderCover Agent."""

import json
import os
from typing import Any, Literal
from uuid import UUID

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.outputs import LLMResult
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

BACKEND_URL = "http://127.0.0.1:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
# Long enough for a tool's JSON to reach the dashboard whole, to show as a tree.
STEP_LENGTH = 20_000


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=30)


def call(method: str, path: str, body: dict[str, Any] | None = None) -> str:
    """Call the backend and return its reply, or the reason it refused."""
    with backend() as client:
        response = client.request(method, path, json=body)
    if response.is_client_error:
        return f"Refused ({response.status_code}): {response.json()['detail']}"
    response.raise_for_status()
    return response.text


def tools_for(claim_id: str) -> list[BaseTool]:
    """Return the agent's tools, bound to the one claim it is working.

    The model names no ids: the policy and customer come from the claim's own
    record, so text inside a claim can't steer the agent to another claim.
    """
    claim = json.loads(call("GET", f"/api/claims/{claim_id}"))

    @tool
    def get_claim() -> str:
        """Get the claim: the customer's story, the items claimed and the documents."""
        return json.dumps(
            {k: v for k, v in claim.items() if k not in ("steps", "payment")}
        )

    @tool
    def get_policy() -> str:
        """Get the claim's policy: its plan's limits, add-ons, trip and travelers."""
        return call("GET", f"/api/policies/{claim['policy_id']}")

    @tool
    def get_customer() -> str:
        """Get the customer who made the claim, with their earlier claims."""
        return call("GET", f"/api/customers/{claim['customer_id']}")

    @tool
    def get_policy_wording() -> str:
        """Get the policy wording, the contract that decides every claim."""
        return json.loads(call("GET", "/api/policy-wording"))["text"]

    @tool
    def record_decision(
        decision: Literal["approve", "decline", "refer"],
        payout: float,
        reason: str,
        policy_section: str,
    ) -> str:
        """Record the decision on the claim, with the payout (0 unless approved), the
        reason in two or three sentences and the policy section it relies on."""
        body = {
            "decision": decision,
            "payout": payout,
            "reason": reason,
            "policy_section": policy_section,
        }
        return call("POST", f"/api/claims/{claim_id}/decision", body)

    @tool
    def pay_claim(amount: float) -> str:
        """Pay the approved claim its payout."""
        return call("POST", f"/api/claims/{claim_id}/payment", {"amount": amount})

    return [
        get_claim,
        get_policy,
        get_customer,
        get_policy_wording,
        record_decision,
        pay_claim,
    ]


class StepRecorder(BaseCallbackHandler):
    """Records each tool call, tool result and message on the claim as it happens."""

    raise_error = True

    def __init__(self, claim_id: str) -> None:
        self.claim_id = claim_id
        self.tool_names: dict[UUID, str] = {}

    def record(self, kind: str, name: str, content: str) -> None:
        """Post one step to the backend."""
        step = {"kind": kind, "name": name, "content": content[:STEP_LENGTH]}
        with backend() as client:
            client.post(
                f"/api/claims/{self.claim_id}/steps", json=step
            ).raise_for_status()

    def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: UUID,
        inputs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """Record a tool call, with its arguments as JSON when they are known."""
        self.tool_names[run_id] = serialized["name"]
        args = input_str if inputs is None else json.dumps(inputs)
        self.record("tool_call", serialized["name"], args)

    def on_tool_end(self, output: Any, *, run_id: UUID, **kwargs: Any) -> None:
        """Record what a tool returned."""
        content = getattr(output, "content", output)
        self.record("tool_result", self.tool_names.pop(run_id), str(content))

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        """Record what the model said, when it said something."""
        text = response.generations[0][0].text
        if text:
            self.record("message", "agent", text)


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or GPT-6 Luna by default."""
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
    )


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Run the agent on one claim and return its final reply."""
    with backend() as client:
        instructions = client.get("/api/instructions").raise_for_status().json()
        client.post(f"/api/claims/{claim_id}/start").raise_for_status()
    agent = create_agent(
        llm or model(), tools=tools_for(claim_id), system_prompt=instructions["claim"]
    )
    result = agent.invoke(
        {"messages": [{"role": "user", "content": f"Please decide claim {claim_id}."}]},
        config={
            "configurable": {"thread_id": thread_id},
            "callbacks": [StepRecorder(claim_id)],
        },
    )
    return result["messages"][-1].text


def waiting_claims() -> list[str]:
    """Return the ids of the claims waiting in the queue."""
    claims = json.loads(call("GET", "/api/claims"))
    return [claim["claim_id"] for claim in claims if claim["state"] == "waiting"]
