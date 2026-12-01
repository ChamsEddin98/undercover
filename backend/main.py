"""The UnderCover backend."""

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from sqlalchemy import Connection, Table, select

from backend import db

INSTRUCTIONS = Path(__file__).resolve().parent / "instructions.md"

app = FastAPI(title="UnderCover")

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
