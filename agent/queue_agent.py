"""The UnderCover Agent's queue agent: works the queue, a fresh claim agent each."""

import json
import threading
from collections import Counter
from collections.abc import Callable
from typing import Any, Literal
from uuid import uuid4

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    ModelRetryMiddleware,
    hook_config,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel

from agent import main
from agent.logs import LOG

# How many claims are worked at the same time.
CONCURRENCY = 3
# How many times the agent is sent back for claims it missed.
MISSED_CHECKS = 3

ClaimModels = Callable[[str], BaseChatModel]

# How a claim's state reads in a line for the queue agent.
STANDING = {
    "waiting": "back in the queue",
    "needs_handler": "left for a handler",
    "awaiting_signoff": "decided, waiting for sign-off",
}


class TodoItem(BaseModel):
    claim_id: str
    text: str
    status: Literal["todo", "in_progress", "done", "left_for_handler"]


def outcome(claim: dict[str, Any]) -> str:
    """Return a to-do status for where a claim stands after it was worked."""
    if claim["state"] == "needs_handler":
        return "left_for_handler"
    return "todo" if claim["state"] == "waiting" else "done"


def failure_note(claim_id: str, error: Exception) -> str:
    """Log a failure in full, and return a short note that is safe to show.

    The note has the error's type, the HTTP status if there is one, and a ref to
    the full error in the agent's log, never the error's own text.
    """
    ref = uuid4().hex[:8]
    LOG.error("%s failed, ref %s", claim_id, ref, exc_info=error)
    status = (
        f" {error.response.status_code}"
        if isinstance(error, httpx.HTTPStatusError)
        else ""
    )
    return f"{type(error).__name__}{status} (ref {ref} in logs/agent.log)"


def report(claim: dict[str, Any]) -> str:
    """Say where a claim stands, from its record alone.

    This is all the queue agent learns about a claim: the claim agent's own
    words never reach it, so text inside one claim can't steer the run.
    """
    parts = [claim["claim_id"], STANDING.get(claim["state"], claim["state"])]
    if claim["decision"]:
        parts += [claim["decision"], f"${claim['payout']:,.2f}"]
    return " | ".join(parts)


def work(claim_id: str, llm: BaseChatModel | None = None) -> str:
    """Work one claim with a fresh claim agent, and put right what fails.

    A claim that fails before its decision is released: back in the queue, or
    left for a handler. An approval within the limit that went unpaid is paid.
    Both go with this worker's lease, so they happen only while it still holds
    the claim: a claim someone else took is never touched. Returns a line, built
    from the claim's record, saying where the claim stands.
    """
    lease = main.Lease(claim_id)
    failure = ""
    try:
        main.run(lease, f"{claim_id}-{uuid4().hex[:8]}", llm)
    except main.NotWaiting as refused:
        return f"Refused: {refused}"
    except Exception as error:  # any failure is put right below
        failure = failure_note(claim_id, error)
    if lease.token is None:
        return f"{claim_id} | failed before starting: {failure} | still waiting"
    claim = main.get(f"/api/claims/{claim_id}")
    if claim["state"] == "in_progress" and claim["decision"] == "approve":
        paid = lease.call(
            "POST", f"/api/claims/{claim_id}/payment", {"amount": claim["payout"]}
        )
        if not paid.startswith("Refused"):
            claim = json.loads(paid)
    if not failure:
        return report(claim)
    if claim["decision"] is None:
        released = lease.call(
            "POST", f"/api/claims/{claim_id}/release", {"error": failure}
        )
        if released.startswith("Refused"):
            return f"{claim_id} | failed: {failure} | another worker holds it now"
        return f"{report(json.loads(released))} | failed: {failure}"
    return f"{report(claim)} | the agent failed after deciding: {failure}"


def summary(claims: list[dict[str, Any]]) -> str:
    """Write the run's summary for the handlers, in code, from the claims' records."""
    decisions = Counter(claim["decision"] for claim in claims)
    left = sum(claim["state"] == "needs_handler" for claim in claims)
    paid = sum(claim["payment"]["amount"] for claim in claims if claim["payment"])
    lines = [
        f"Approved {decisions['approve']}, declined {decisions['decline']}, "
        f"referred {decisions['refer']}, left for a handler {left}, "
        f"total paid ${paid:,.2f}"
    ]
    for claim in claims:
        if claim["state"] == "awaiting_signoff":
            lines.append(
                f"{claim['claim_id']}: approved at ${claim['payout']:,.2f}, "
                "waiting for a handler's sign-off"
            )
        elif claim["decision"] == "refer":
            lines.append(f"{claim['claim_id']}: referred to a handler")
        elif claim["state"] == "needs_handler":
            lines.append(f"{claim['claim_id']}: failed twice, left for a handler")
    return "\n".join(lines)


class QueueRun:
    """One run of the queue: its cap, its to-do list and the claims it took on."""

    def __init__(self, cap: int, claim_models: ClaimModels | None = None) -> None:
        self.cap = cap
        self.claim_models = claim_models
        self.run_id = json.loads(main.call("POST", "/api/runs", {"cap": cap}))["run_id"]
        self.taken: list[str] = []
        self.working: set[str] = set()
        # The status code set for each claim it worked, which the model can't change.
        self.statuses: dict[str, str] = {}
        self.todos: list[dict[str, str]] = []
        self.finished = False
        self.lock = threading.Lock()

    def finish(self) -> str:
        """Finish the run with a summary written in code from its claims' records."""
        claims = [main.get(f"/api/claims/{claim_id}") for claim_id in self.taken]
        finish = {"summary": summary(claims)}
        result = main.call("POST", f"/api/runs/{self.run_id}/finish", finish)
        self.finished = not result.startswith("Refused")
        return result

    def save_todos(self) -> None:
        main.call("PUT", f"/api/runs/{self.run_id}/todos", {"items": self.todos})

    def set_status(self, claim_id: str, status: str) -> None:
        """Set a claim's to-do status, adding an item if the list has none."""
        with self.lock:
            item = next((t for t in self.todos if t["claim_id"] == claim_id), None)
            if item is None:
                item = {"claim_id": claim_id, "text": f"Decide {claim_id}"}
                self.todos.append(item)
            item["status"] = status
            self.statuses[claim_id] = status
            self.save_todos()

    def waiting(self) -> list[dict[str, Any]]:
        """The waiting claims this run may still work: its own retries, then new."""
        claims = [c for c in main.get("/api/claims") if c["state"] == "waiting"]
        retries = [c for c in claims if c["claim_id"] in self.taken]
        new = [c for c in claims if c["claim_id"] not in self.taken]
        return retries + new[: self.cap - len(self.taken)]

    def missed(self) -> list[str]:
        """The claims within the cap that are still waiting."""
        return [claim["claim_id"] for claim in self.waiting()]

    def take(self, claim_id: str) -> str | None:
        """Take on a claim and mark it as being worked, or return why not.

        The check and the mark are under one lock, so two calls for the same
        claim in one turn can't both take it.
        """
        with self.lock:
            if claim_id in self.working:
                return f"{claim_id} is being worked now"
            found = main.call("GET", f"/api/claims/{claim_id}")
            if found.startswith("Refused"):
                return found
            claim = json.loads(found)
            if claim["state"] != "waiting":
                return f"{claim_id} is {claim['state']}, not waiting"
            if claim_id not in self.taken:
                if len(self.taken) >= self.cap:
                    return f"This run's cap of {self.cap} claims is reached"
                self.taken.append(claim_id)
            self.working.add(claim_id)
        return None

    def tools(self) -> list[BaseTool]:
        @tool
        def list_waiting_claims() -> str:
            """List the waiting claims this run may work, up to its cap."""
            fields = ("claim_id", "claim_type", "summary", "amount_claimed")
            return json.dumps([{k: c[k] for k in fields} for c in self.waiting()])

        @tool
        def write_todos(items: list[TodoItem]) -> str:
            """Replace the run's to-do list: one item for each claim to work."""
            with self.lock:
                # A claim this run has worked keeps the status code gave it.
                self.todos = [
                    {**item.model_dump(), "status": self.statuses[item.claim_id]}
                    if item.claim_id in self.statuses
                    else item.model_dump()
                    for item in items
                ]
                self.save_todos()
            return f"The to-do list has {len(items)} items."

        @tool
        def work_claim(claim_id: str) -> str:
            """Give one claim to a fresh claim agent, and get its one-line reply."""
            refused = self.take(claim_id)
            if refused:
                return f"Refused: {refused}"
            try:
                self.set_status(claim_id, "in_progress")
                llm = self.claim_models(claim_id) if self.claim_models else None
                reply = work(claim_id, llm)
                if not reply.startswith("Refused"):
                    claim = main.get(f"/api/claims/{claim_id}")
                    self.set_status(claim_id, outcome(claim))
                return reply
            finally:
                with self.lock:
                    self.working.discard(claim_id)

        @tool
        def finish_run() -> str:
            """Finish the run; code writes the summary for the claims handlers."""
            result = self.finish()
            return "The run is finished." if self.finished else result

        return [list_waiting_claims, write_todos, work_claim, finish_run]


class MissedClaims(AgentMiddleware):
    """Before the queue agent finishes, sends it back for claims it missed."""

    def __init__(self, queue_run: QueueRun) -> None:
        super().__init__()
        self.queue_run = queue_run
        self.checks = 0

    @hook_config(can_jump_to=["model"])
    def after_agent(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        missed = self.queue_run.missed()
        if (not missed and self.queue_run.finished) or self.checks >= MISSED_CHECKS:
            return None
        self.checks += 1
        if missed:
            note = (
                f"Before you finish: these claims within this run's cap are still "
                f"waiting: {', '.join(missed)}. Work them, then call finish_run."
            )
        else:
            note = "Every claim is worked. Call finish_run."
        return {"messages": [HumanMessage(note)], "jump_to": "model"}


def run_queue(
    cap: int,
    llm: BaseChatModel | None = None,
    claim_models: ClaimModels | None = None,
) -> str:
    """Work up to cap waiting claims with the queue agent; return its summary."""
    queue_run = QueueRun(cap, claim_models)
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        ModelRetryMiddleware(max_retries=main.RETRIES, initial_delay=main.RETRY_DELAY),
        ModelCallLimitMiddleware(run_limit=2 * cap + 20, exit_behavior="end"),
        MissedClaims(queue_run),
    ]
    agent = create_agent(
        llm or main.model(),
        tools=queue_run.tools(),
        system_prompt=main.get("/api/instructions")["queue"],
        middleware=middleware,
    )
    agent.invoke(
        {"messages": [{"role": "user", "content": "Please work the queue."}]},
        config={"max_concurrency": CONCURRENCY},
    )
    if not queue_run.finished:
        queue_run.finish()
    return main.get("/api/runs/current")["summary"]
