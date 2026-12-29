"""UnderCover's database: SQLAlchemy Core tables on SQLite, filled from data/."""

import json
import os
import threading
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Engine,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    insert,
)

DATA = Path(__file__).resolve().parent.parent / "data"
DEFAULT_DB = Path(__file__).resolve().parent.parent / "undercover.db"

metadata = MetaData()

claims = Table(
    "claims",
    metadata,
    Column("claim_id", String, primary_key=True),
    Column("policy_id", String, nullable=False),
    Column("customer_id", String, nullable=False),
    Column("claim_type", String, nullable=False),
    Column("submitted_on", String, nullable=False),
    Column("incident_date", String, nullable=False),
    Column("incident_location", String, nullable=False),
    Column("summary", Text, nullable=False),
    Column("story", Text, nullable=False),
    Column("items", JSON, nullable=False),
    Column("amount_claimed", Float, nullable=False),
    Column("documents", JSON, nullable=False),
    Column("state", String, nullable=False),
    Column("attempts", Integer, nullable=False),
    # The fencing token: it goes up each time the claim is taken or released, and
    # every write about the claim must carry the current one.
    Column("lease_token", Integer, nullable=False),
    # When the worker holding the claim stops counting as alive, unless it renews.
    Column("lease_expires_at", String),
    Column("decision", String),
    Column("payout", Float),
    Column("reason", Text),
    Column("policy_section", Text),
)

policies = Table(
    "policies",
    metadata,
    Column("policy_id", String, primary_key=True),
    Column("record", JSON, nullable=False),
)

customers = Table(
    "customers",
    metadata,
    Column("customer_id", String, primary_key=True),
    Column("record", JSON, nullable=False),
)

plans = Table(
    "plans",
    metadata,
    Column("plan", String, primary_key=True),
    Column("record", JSON, nullable=False),
)

add_ons = Table(
    "add_ons",
    metadata,
    Column("add_on", String, primary_key=True),
    Column("record", JSON, nullable=False),
)

handlers = Table(
    "handlers",
    metadata,
    Column("handler_id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("role", String, nullable=False),
    Column("email", String, nullable=False),
    Column("can_approve_over_limit", Boolean, nullable=False),
)

steps = Table(
    "steps",
    metadata,
    Column("step_id", Integer, primary_key=True, autoincrement=True),
    Column("claim_id", ForeignKey("claims.claim_id"), nullable=False),
    Column("kind", String, nullable=False),
    Column("name", String, nullable=False),
    Column("content", Text, nullable=False),
    Column("created_at", String, nullable=False),
)

payments = Table(
    "payments",
    metadata,
    Column("claim_id", ForeignKey("claims.claim_id"), primary_key=True),
    Column("amount", Float, nullable=False),
    Column("signed_off_by", String),
    Column("paid_at", String, nullable=False),
)

runs = Table(
    "runs",
    metadata,
    Column("run_id", Integer, primary_key=True, autoincrement=True),
    Column("cap", Integer, nullable=False),
    Column("state", String, nullable=False),
    Column("todos", JSON, nullable=False),
    Column("summary", Text),
    Column("started_at", String, nullable=False),
    Column("finished_at", String),
)

_engine: Engine | None = None
_engine_lock = threading.Lock()


def read_json(name: str):
    """Read one of UnderCover's JSON files from data/."""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def seed(engine: Engine) -> None:
    """Create the tables and fill them from data/, leaving out data/evals/."""
    metadata.drop_all(engine)
    metadata.create_all(engine)
    plan_data = read_json("plans.json")
    with engine.begin() as conn:
        conn.execute(
            insert(claims),
            [
                {
                    **{k: v for k, v in claim.items() if k != "status"},
                    "state": "waiting",
                    "attempts": 0,
                    "lease_token": 0,
                }
                for claim in read_json("claims.json")
            ],
        )
        conn.execute(
            insert(policies),
            [
                {"policy_id": p["policy_id"], "record": p}
                for p in read_json("policies.json")
            ],
        )
        conn.execute(
            insert(customers),
            [
                {"customer_id": c["customer_id"], "record": c}
                for c in read_json("customers.json")
            ],
        )
        conn.execute(
            insert(plans),
            [{"plan": p["plan"], "record": p} for p in plan_data["plans"]],
        )
        conn.execute(
            insert(add_ons),
            [{"add_on": a["add_on"], "record": a} for a in plan_data["add_ons"]],
        )
        conn.execute(insert(handlers), read_json("handlers.json"))


def engine() -> Engine:
    """Return the database engine, creating and seeding the database if it's new.

    Under a lock, so two first requests at once can't both seed a new database.
    """
    global _engine  # noqa: PLW0603
    with _engine_lock:
        if _engine is None:
            path = Path(os.getenv("UNDERCOVER_DB", str(DEFAULT_DB)))
            is_new = not path.exists()
            new_engine = create_engine(f"sqlite:///{path}")
            if is_new:
                seed(new_engine)
            _engine = new_engine
        return _engine


def reset() -> None:
    """Forget the engine, so the next call opens the database in the environment."""
    global _engine  # noqa: PLW0603
    if _engine is not None:
        _engine.dispose()
    _engine = None
