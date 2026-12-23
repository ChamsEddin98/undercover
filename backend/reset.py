"""Put every claim back in the queue: `uv run -m backend.reset`.

Refills the database from data/, so decisions, steps and payments are gone. It works
while the backend runs; reload the dashboard afterwards to see the fresh queue.
"""

from backend import db


def main() -> None:
    """Refill the database from data/ and say which file it reset."""
    engine = db.engine()
    db.seed(engine)
    print(f"Reset {engine.url.database}: every claim is back in the queue.")


if __name__ == "__main__":
    main()
