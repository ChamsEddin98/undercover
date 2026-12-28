"""The UnderCover Agent's claim agent: decides one claim from a clean start."""

import json
import os
from typing import Any, Literal
from uuid import UUID

import httpx
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    ToolRetryMiddleware,
)
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.outputs import LLMResult
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv(override=True)

BACKEND_URL = "http://127.0.0.1:8000"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
# Each provider keeps its own cache, so the default model's calls stay with these,
# in this order. Alibaba's cached tokens cost a fiftieth of its normal input.
PROVIDERS = ["alibaba", "deepinfra/fp8"]
# The wording sections every claim needs, put in the system prompt so that its
# start is the same for every claim and the provider can cache it.
SHARED_SECTIONS = [1, 9, 10, 11, 12]
# Long enough for a tool's JSON to reach the dashboard whole, to show as a tree.
STEP_LENGTH = 20_000
MODEL_CALL_LIMIT = 20
RETRIES = 2
RETRY_DELAY = 1.0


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


def get(path: str) -> Any:
    """Read JSON from the backend, raising on any error."""
    with backend() as client:
        return client.get(path).raise_for_status().json()


def tools_for(claim_id: str) -> list[BaseTool]:
    """Return the claim agent's tools, bound to the one claim it is working.

    The model names no ids: the policy and customer come from the claim's own
    record, so text inside a claim can't steer the agent to another claim.
    """
    claim = get(f"/api/claims/{claim_id}")

    @tool
    def get_claim() -> str:
        """Get the claim: the story, the items claimed and each document in full."""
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
    def get_claim_facts() -> str:
        """Get the facts code calculated for the claim: dates, totals and limits."""
        return call("GET", f"/api/claims/{claim_id}/facts")

    @tool
    def list_sections() -> str:
        """List the numbered sections of the policy wording and the claims manual."""
        return call("GET", "/api/documents")

    @tool
    def read_section(document: Literal["wording", "manual"], number: int) -> str:
        """Read one numbered section of the policy wording or the claims manual."""
        return call("GET", f"/api/documents/{document}/sections/{number}")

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
        get_claim_facts,
        list_sections,
        read_section,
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
    """Return the model named in MODEL_NAME, or DeepSeek V4.1 Flash by default.

    Only the default model is held to its providers: they may not serve another.
    """
    name = os.getenv("MODEL_NAME")
    pinned = {"provider": {"order": PROVIDERS, "allow_fallbacks": False}}
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(os.environ["OPENROUTER_API_KEY"]),
        reasoning_effort=None if name else "low",
        extra_body=None if name else pinned,
        timeout=120,
    )


def middleware() -> list[AgentMiddleware[Any, Any, Any]]:
    """Retry the model and the tools, and stop an agent that goes in circles."""
    return [
        ModelRetryMiddleware(
            max_retries=RETRIES, initial_delay=RETRY_DELAY, on_failure="error"
        ),
        ToolRetryMiddleware(
            max_retries=RETRIES, initial_delay=RETRY_DELAY, on_failure="error"
        ),
        ModelCallLimitMiddleware(run_limit=MODEL_CALL_LIMIT, exit_behavior="error"),
    ]


def claim_prompt() -> str:
    """Return the claim agent's system prompt, the same text for every claim."""
    sections = [
        get(f"/api/documents/wording/sections/{number}")["text"]
        for number in SHARED_SECTIONS
    ]
    return "\n\n".join([get("/api/instructions")["claim"], *sections])


class NotWaiting(Exception):
    """The claim could not be started, so this run must leave it alone."""


def run(claim_id: str, thread_id: str, llm: BaseChatModel | None = None) -> str:
    """Run the claim agent on one claim and return its one-line reply.

    Raises NotWaiting when the claim can't be started, and any other error when
    the agent fails; the caller decides what happens to the claim.
    """
    system_prompt = claim_prompt()
    with backend() as client:
        started = client.post(f"/api/claims/{claim_id}/start")
    if started.status_code == httpx.codes.CONFLICT:
        raise NotWaiting(started.json()["detail"])
    started.raise_for_status()
    agent = create_agent(
        llm or model(),
        tools=tools_for(claim_id),
        system_prompt=system_prompt,
        middleware=middleware(),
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
    return [
        claim["claim_id"] for claim in get("/api/claims") if claim["state"] == "waiting"
    ]
