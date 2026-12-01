"""The UnderCover backend."""

import asyncio
from collections.abc import AsyncIterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Connection, Table, insert, select, update

from backend import db, events

INSTRUCTIONS = Path(__file__).resolve().parent / "instructions.md"

PAYOUT_LIMIT = db.read_json("company.json")["payout_approval_limit"]
PING_SECONDS = 15

app = FastAPI(title="UnderCover")


class StepIn(BaseModel):
    kind: Literal["tool_call", "tool_result", "message"]
    name: str
    content: str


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


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions() -> dict[str, str]:
    """Get the UnderCover Agent's instructions."""
    return {"text": INSTRUCTIONS.read_text(encoding="utf-8")}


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
    """Mark a waiting claim as in progress, before the agent works it."""
    with db.engine().begin() as conn:
        claim = full_claim(conn, claim_id)
        if claim["state"] != "waiting":
            raise HTTPException(409, f"{claim_id} is {claim['state']}, not waiting")
        move(conn, claim_id, "waiting", state="in_progress")
    return publish_claim(claim_id)


@app.post("/api/claims/{claim_id}/steps", operation_id="record_step")
def record_step(claim_id: str, step: StepIn) -> dict[str, Any]:
    """Record one step the agent took on a claim."""
    with db.engine().begin() as conn:
        full_claim(conn, claim_id)
        values = {**step.model_dump(), "claim_id": claim_id, "created_at": now()}
        step_id = conn.execute(
            insert(db.steps).values(**values).returning(db.steps.c.step_id)
        ).scalar_one()
    saved = {**values, "step_id": step_id}
    events.bus.publish("step_added", saved)
    return saved


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(claim_id: str, decision: DecisionIn) -> dict[str, Any]:
    """Record the decision on a claim: approve with a payout, decline or refer."""
    if decision.decision != "approve" and decision.payout != 0:
        raise HTTPException(422, "Only an approval carries a payout")
    if decision.decision == "approve" and decision.payout == 0:
        raise HTTPException(422, "An approval carries a payout")
    with db.engine().begin() as conn:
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
def pay_claim(claim_id: str, payment: PaymentIn) -> dict[str, Any]:
    """Pay an approved claim its payout; over the limit, a handler pays on sign-off."""
    with db.engine().begin() as conn:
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
