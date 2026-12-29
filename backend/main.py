"""The UnderCover backend."""

import asyncio
from collections.abc import AsyncIterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Connection, Table, insert, select, update

from backend import db, documents, events, facts

INSTRUCTIONS = Path(__file__).resolve().parent / "instructions"

PAYOUT_LIMIT = db.read_json("company.json")["payout_approval_limit"]
PING_SECONDS = 15
# A claim that fails this many times is left for a handler.
MAX_ATTEMPTS = 2
# How long a worker holds a claim without renewing; after that it counts as gone.
LEASE_SECONDS = 120

app = FastAPI(title="UnderCover")


# The current lease token, which every write about a claim must carry.
LeaseToken = Annotated[int, Header(alias="Lease-Token")]


class StepIn(BaseModel):
    kind: Literal["tool_call", "tool_result", "message", "error"]
    name: str
    content: str


class ReleaseIn(BaseModel):
    error: str = Field(min_length=1)


class RunIn(BaseModel):
    cap: int = Field(ge=1)


class TodoIn(BaseModel):
    claim_id: str
    text: str = Field(min_length=1)
    status: Literal["todo", "in_progress", "done", "left_for_handler"]


class TodosIn(BaseModel):
    items: list[TodoIn]


class FinishIn(BaseModel):
    summary: str = Field(min_length=1)


class DecisionIn(BaseModel):
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(ge=0)
    reason: str = Field(min_length=1)
    policy_section: str = Field(min_length=1)


class PaymentIn(BaseModel):
    amount: float = Field(gt=0)


class SignOffIn(BaseModel):
    handler_id: str


CLAIM_ROW = [
    db.claims.c.claim_id,
    db.claims.c.claim_type,
    db.claims.c.summary,
    db.claims.c.amount_claimed,
    db.claims.c.submitted_on,
    db.claims.c.state,
    db.claims.c.decision,
    db.claims.c.payout,
]


def record(conn: Connection, table: Table, key: str) -> dict[str, Any]:
    """Return the record stored under key, or raise a 404."""
    row = conn.execute(
        select(table.c.record).where(table.primary_key.columns[0] == key)
    ).scalar()
    if row is None:
        raise HTTPException(404, f"{key} not found")
    return row


def claim_row(conn: Connection, claim_id: str) -> dict[str, Any]:
    """Return a claim as it appears in the queue."""
    row = conn.execute(select(*CLAIM_ROW).where(db.claims.c.claim_id == claim_id)).one()
    return dict(row._mapping)


def full_claim(conn: Connection, claim_id: str) -> dict[str, Any]:
    """Return a claim with its steps and payment, or raise a 404."""
    row = conn.execute(
        select(db.claims).where(db.claims.c.claim_id == claim_id)
    ).first()
    if row is None:
        raise HTTPException(404, f"{claim_id} not found")
    steps = conn.execute(
        select(db.steps)
        .where(db.steps.c.claim_id == claim_id)
        .order_by(db.steps.c.step_id)
    ).all()
    payment = conn.execute(
        select(db.payments).where(db.payments.c.claim_id == claim_id)
    ).first()
    return {
        **row._mapping,
        "steps": [dict(step._mapping) for step in steps],
        "payment": dict(payment._mapping) if payment else None,
    }


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/claims", operation_id="list_claims")
def list_claims() -> list[dict[str, Any]]:
    """List every claim in the queue with its state."""
    with db.engine().connect() as conn:
        rows = conn.execute(select(*CLAIM_ROW).order_by(db.claims.c.claim_id)).all()
    return [dict(row._mapping) for row in rows]


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str) -> dict[str, Any]:
    """Get one claim in full, with the agent's steps, decision and payment."""
    with db.engine().connect() as conn:
        return full_claim(conn, claim_id)


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(policy_id: str) -> dict[str, Any]:
    """Get a policy with its plan's limits and its add-ons."""
    with db.engine().connect() as conn:
        policy = record(conn, db.policies, policy_id)
        plan = record(conn, db.plans, policy["plan"])
        add_ons = [record(conn, db.add_ons, name) for name in policy["add_ons"]]
    deductible_applies_to = db.read_json("plans.json")["deductible_applies_to"]
    return {
        **policy,
        "plan_details": {**plan, "deductible_applies_to": deductible_applies_to},
        "add_on_details": add_ons,
    }


@app.get("/api/customers/{customer_id}", operation_id="get_customer")
def get_customer(customer_id: str) -> dict[str, Any]:
    """Get a customer with their earlier claims."""
    with db.engine().connect() as conn:
        return record(conn, db.customers, customer_id)


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording() -> dict[str, str]:
    """Get the policy wording, the contract with the customer."""
    return {"text": (db.DATA / "policy_wording.md").read_text(encoding="utf-8")}


@app.get("/api/documents", operation_id="list_sections")
def list_sections() -> dict[str, Any]:
    """List the numbered sections of the policy wording and the claims manual."""
    return {
        document: {
            "title": documents.title(document),
            "sections": [
                {"number": number, "title": section["title"]}
                for number, section in documents.sections(document).items()
            ],
        }
        for document in documents.FILES
    }


@app.get("/api/documents/{document}/sections/{number}", operation_id="read_section")
def read_section(document: str, number: int) -> dict[str, Any]:
    """Read one numbered section of the policy wording or the claims manual."""
    if document not in documents.FILES:
        raise HTTPException(404, f"No document {document}: use wording or manual")
    section = documents.sections(document).get(number)
    if section is None:
        raise HTTPException(404, f"The {document} has no section {number}")
    return {"document": document, "number": number, **section}


@app.get("/api/claims/{claim_id}/facts", operation_id="get_claim_facts")
def get_claim_facts(claim_id: str) -> dict[str, Any]:
    """Get the facts that code calculates for a claim: dates, totals and limits."""
    with db.engine().connect() as conn:
        claim = full_claim(conn, claim_id)
        policy = record(conn, db.policies, claim["policy_id"])
        plan = record(conn, db.plans, policy["plan"])
        customer = record(conn, db.customers, claim["customer_id"])
        queued = conn.execute(
            select(db.claims.c.claim_id, db.claims.c.submitted_on).where(
                db.claims.c.customer_id == claim["customer_id"]
            )
        ).all()
    earlier = [
        {"claim_id": row.claim_id, "filed_on": row.submitted_on} for row in queued
    ] + customer["previous_claims"]
    return facts.claim_facts(claim, policy, plan["per_item_limit"], earlier)


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> dict[str, str]:
    """Get the agent's instructions for running the queue and for working a claim."""
    return {
        name: (INSTRUCTIONS / f"{name}.md").read_text(encoding="utf-8")
        for name in ("queue", "claim")
    }


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers() -> list[dict[str, Any]]:
    """List the claims handlers."""
    with db.engine().connect() as conn:
        rows = conn.execute(
            select(db.handlers).order_by(db.handlers.c.handler_id)
        ).all()
    return [dict(row._mapping) for row in rows]


def now() -> str:
    """Return the current time in UTC as ISO 8601."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def lease_until() -> str:
    """Return when a lease taken or renewed now runs out."""
    later = datetime.now(UTC) + timedelta(seconds=LEASE_SECONDS)
    return later.isoformat(timespec="seconds")


def hold(conn: Connection, claim_id: str, token: int) -> None:
    """Check that token is the claim's current lease, and renew the lease.

    The check and the renewal are one UPDATE, so a worker whose lease was taken
    over, or released, can never write about the claim again.
    """
    result = conn.execute(
        update(db.claims)
        .where(
            db.claims.c.claim_id == claim_id,
            db.claims.c.lease_token == token,
            # A claim never taken, or released, has no lease for anyone to hold.
            db.claims.c.lease_expires_at.is_not(None),
        )
        .values(lease_expires_at=lease_until())
    )
    if result.rowcount == 0:
        full_claim(conn, claim_id)
        raise HTTPException(
            409, f"Lease {token} on {claim_id} is no longer current: stop working it"
        )


def move(
    conn: Connection,
    claim_id: str,
    from_state: str,
    *conditions: ColumnElement[bool],
    **values: Any,
) -> None:
    """Update a claim only if it's still in from_state and meets the conditions.

    The check and the write are one UPDATE, so two requests can't both pass.
    """
    result = conn.execute(
        update(db.claims)
        .where(
            db.claims.c.claim_id == claim_id,
            db.claims.c.state == from_state,
            *conditions,
        )
        .values(**values)
    )
    if result.rowcount == 0:
        raise HTTPException(409, f"{claim_id} is no longer {from_state}")


def publish_claim(claim_id: str) -> dict[str, Any]:
    """Tell the dashboard a claim changed, and return the claim in full."""
    with db.engine().connect() as conn:
        events.bus.publish("claim_updated", claim_row(conn, claim_id))
        return full_claim(conn, claim_id)


def pay(
    conn: Connection,
    claim_id: str,
    from_state: str,
    amount: float,
    signed_off_by: str | None,
) -> None:
    """Mark the claim decided and record the payment."""
    move(conn, claim_id, from_state, state="decided")
    conn.execute(
        insert(db.payments).values(
            claim_id=claim_id,
            amount=amount,
            signed_off_by=signed_off_by,
            paid_at=now(),
        )
    )


@app.post("/api/claims/{claim_id}/start", operation_id="start_claim")
def start_claim(claim_id: str) -> dict[str, Any]:
    """Take a waiting claim to work it, with a new lease token for every write."""
    with db.engine().begin() as conn:
        claim = full_claim(conn, claim_id)
        if claim["state"] != "waiting":
            raise HTTPException(409, f"{claim_id} is {claim['state']}, not waiting")
        move(
            conn,
            claim_id,
            "waiting",
            state="in_progress",
            lease_token=db.claims.c.lease_token + 1,
            lease_expires_at=lease_until(),
        )
    return publish_claim(claim_id)


@app.post("/api/claims/{claim_id}/lease", operation_id="renew_lease")
def renew_lease(claim_id: str, token: LeaseToken) -> dict[str, Any]:
    """Renew the lease on a claim, to show the worker holding it is still alive."""
    with db.engine().begin() as conn:
        hold(conn, claim_id, token)
        expires = conn.execute(
            select(db.claims.c.lease_expires_at).where(db.claims.c.claim_id == claim_id)
        ).scalar_one()
    return {"claim_id": claim_id, "lease_token": token, "lease_expires_at": expires}


def add_step(conn: Connection, claim_id: str, step: StepIn) -> dict[str, Any]:
    """Store one step on a claim and return it; publish it once committed."""
    values = {**step.model_dump(), "claim_id": claim_id, "created_at": now()}
    step_id = conn.execute(
        insert(db.steps).values(**values).returning(db.steps.c.step_id)
    ).scalar_one()
    return {**values, "step_id": step_id}


@app.post("/api/claims/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, step: StepIn, token: LeaseToken) -> dict[str, Any]:
    """Record one step the agent took on a claim."""
    with db.engine().begin() as conn:
        hold(conn, claim_id, token)
        saved = add_step(conn, claim_id, step)
    events.bus.publish("step_added", saved)
    return saved


def release(conn: Connection, claim_id: str, error: str) -> dict[str, Any]:
    """Put an undecided claim back in the queue, or leave it for a handler.

    The lease token goes up, so the worker that held the claim can't write again.
    Returns the error step, to publish once committed.
    """
    claim = full_claim(conn, claim_id)
    attempts = claim["attempts"] + 1
    state = "waiting" if attempts < MAX_ATTEMPTS else "needs_handler"
    move(
        conn,
        claim_id,
        "in_progress",
        db.claims.c.decision.is_(None),
        state=state,
        attempts=attempts,
        lease_token=db.claims.c.lease_token + 1,
        lease_expires_at=None,
    )
    return add_step(conn, claim_id, StepIn(kind="error", name="agent", content=error))


@app.post("/api/claims/{claim_id}/release", operation_id="release_claim")
def release_claim(
    claim_id: str, release_in: ReleaseIn, token: LeaseToken
) -> dict[str, Any]:
    """Put a claim that failed before its decision back in the queue, or leave it."""
    with db.engine().begin() as conn:
        hold(conn, claim_id, token)
        step = release(conn, claim_id, release_in.error)
    events.bus.publish("step_added", step)
    return publish_claim(claim_id)


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(
    claim_id: str, decision: DecisionIn, token: LeaseToken
) -> dict[str, Any]:
    """Record the decision on a claim: approve with a payout, decline or refer."""
    if decision.decision != "approve" and decision.payout != 0:
        raise HTTPException(422, "Only an approval carries a payout")
    if decision.decision == "approve" and decision.payout == 0:
        raise HTTPException(422, "An approval carries a payout")
    with db.engine().begin() as conn:
        hold(conn, claim_id, token)
        claim = full_claim(conn, claim_id)
        if claim["state"] != "in_progress" or claim["decision"]:
            raise HTTPException(409, f"{claim_id} is not open for a decision")
        if decision.decision != "approve":
            state = "decided"
        elif decision.payout > PAYOUT_LIMIT:
            state = "awaiting_signoff"
        else:
            state = "in_progress"
        move(
            conn,
            claim_id,
            "in_progress",
            db.claims.c.decision.is_(None),
            **decision.model_dump(),
            state=state,
        )
    return publish_claim(claim_id)


@app.post("/api/claims/{claim_id}/payment", operation_id="pay_claim")
def pay_claim(claim_id: str, payment: PaymentIn, token: LeaseToken) -> dict[str, Any]:
    """Pay an approved claim its payout; over the limit, a handler pays on sign-off."""
    with db.engine().begin() as conn:
        hold(conn, claim_id, token)
        claim = full_claim(conn, claim_id)
        if claim["decision"] != "approve":
            raise HTTPException(409, f"{claim_id} is not approved")
        if claim["payment"]:
            raise HTTPException(409, f"{claim_id} is already paid")
        if claim["payout"] > PAYOUT_LIMIT:
            raise HTTPException(
                403,
                f"A payout over ${PAYOUT_LIMIT:,.2f} needs a handler's sign-off. "
                "The payment is released when a handler signs off.",
            )
        if abs(payment.amount - claim["payout"]) > 0.005:  # noqa: PLR2004
            raise HTTPException(409, f"The approved payout is {claim['payout']:.2f}")
        pay(conn, claim_id, "in_progress", payment.amount, None)
    return publish_claim(claim_id)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off")
def sign_off(claim_id: str, sign_off: SignOffIn) -> dict[str, Any]:
    """Sign off a payout over the limit as a handler, which releases the payment."""
    with db.engine().begin() as conn:
        claim = full_claim(conn, claim_id)
        if claim["state"] != "awaiting_signoff":
            raise HTTPException(409, f"{claim_id} is not waiting for sign-off")
        handler = conn.execute(
            select(db.handlers).where(db.handlers.c.handler_id == sign_off.handler_id)
        ).first()
        if handler is None:
            raise HTTPException(404, f"{sign_off.handler_id} not found")
        if not handler.can_approve_over_limit:
            raise HTTPException(403, f"{handler.name} can't sign off this payout")
        pay(conn, claim_id, "awaiting_signoff", claim["payout"], handler.name)
    return publish_claim(claim_id)


def run_row(conn: Connection, run_id: int) -> dict[str, Any]:
    """Return a run, or raise a 404."""
    row = conn.execute(select(db.runs).where(db.runs.c.run_id == run_id)).first()
    if row is None:
        raise HTTPException(404, f"Run {run_id} not found")
    return dict(row._mapping)


def publish_run(run_id: int) -> dict[str, Any]:
    """Tell the dashboard a run changed, and return it."""
    with db.engine().connect() as conn:
        run = run_row(conn, run_id)
    events.bus.publish("run_updated", run)
    return run


def change_run(run_id: int, **values: Any) -> dict[str, Any]:
    """Update a run that is still running, and publish it."""
    with db.engine().begin() as conn:
        run_row(conn, run_id)
        result = conn.execute(
            update(db.runs)
            .where(db.runs.c.run_id == run_id, db.runs.c.state == "running")
            .values(**values)
        )
        if result.rowcount == 0:
            raise HTTPException(409, f"Run {run_id} is not running")
    return publish_run(run_id)


def stop_runs(conn: Connection) -> tuple[list[int], list[str], list[dict[str, Any]]]:
    """Stop the runs left running, and release the undecided claims whose lease ran out.

    A claim whose lease is still current has a worker alive on it, so it is left
    alone, even when its run is stopped. Returns the stopped runs, the released
    claims and their error steps.
    """
    stopped = conn.execute(select(db.runs).where(db.runs.c.state == "running")).all()
    for run in stopped:
        conn.execute(
            update(db.runs)
            .where(db.runs.c.run_id == run.run_id)
            .values(state="stopped", finished_at=now())
        )
    expired = conn.execute(
        select(db.claims.c.claim_id).where(
            db.claims.c.state == "in_progress",
            db.claims.c.decision.is_(None),
            db.claims.c.lease_expires_at < now(),
        )
    ).scalars()
    released, steps = [], []
    for claim_id in expired:
        steps.append(
            release(conn, claim_id, "The worker went silent before a decision.")
        )
        released.append(claim_id)
    return [run.run_id for run in stopped], released, steps


@app.post("/api/runs", operation_id="start_run")
def start_run(run: RunIn) -> dict[str, Any]:
    """Start a run of at most cap claims; stop old runs and free silent claims."""
    with db.engine().begin() as conn:
        stopped, released, steps = stop_runs(conn)
        run_id = conn.execute(
            insert(db.runs)
            .values(cap=run.cap, state="running", todos=[], started_at=now())
            .returning(db.runs.c.run_id)
        ).scalar_one()
    for step in steps:
        events.bus.publish("step_added", step)
    for claim_id in released:
        publish_claim(claim_id)
    for old in stopped:
        publish_run(old)
    return publish_run(run_id)


@app.put("/api/runs/{run_id}/todos", operation_id="update_todos")
def update_todos(run_id: int, todos: TodosIn) -> dict[str, Any]:
    """Replace a running run's to-do list."""
    return change_run(run_id, todos=[item.model_dump() for item in todos.items])


@app.post("/api/runs/{run_id}/finish", operation_id="finish_run")
def finish_run(run_id: int, finish: FinishIn) -> dict[str, Any]:
    """Finish a run with its summary for the handlers."""
    return change_run(
        run_id, state="finished", summary=finish.summary, finished_at=now()
    )


@app.get("/api/runs/current", operation_id="get_current_run")
def get_current_run() -> dict[str, Any]:
    """Get the latest run of the queue, with its to-do list."""
    with db.engine().connect() as conn:
        run_id = conn.execute(
            select(db.runs.c.run_id).order_by(db.runs.c.run_id.desc()).limit(1)
        ).scalar()
        if run_id is None:
            raise HTTPException(404, "No run yet")
        return run_row(conn, run_id)


@app.get(
    "/api/events", operation_id="stream_events", response_class=EventSourceResponse
)
async def stream_events(request: Request) -> AsyncIterable[ServerSentEvent]:
    """Stream live changes to claims as Server-Sent Events, with a ping when idle."""
    bus = events.bus
    header = request.headers.get("last-event-id", "")
    last_id = int(header) if header.isdigit() else bus.last_id()
    yield ServerSentEvent(comment="connected", retry=2000)
    while True:
        missed = bus.since(last_id)
        if missed is None:
            last_id = bus.last_id()
            yield ServerSentEvent(event="reload", data={}, id=str(last_id))
            continue
        for event in missed:
            yield ServerSentEvent(event=event.type, data=event.data, id=str(event.id))
            last_id = event.id
        try:
            await asyncio.wait_for(bus.wait_after(last_id), PING_SECONDS)
        except TimeoutError:
            yield ServerSentEvent(event="ping", data={})
