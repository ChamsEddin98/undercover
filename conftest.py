import pytest

from backend import db, events


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    """Give every test a fresh database and an empty event buffer."""
    monkeypatch.setenv("UNDERCOVER_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(events, "bus", events.EventBus())
    db.reset()
    yield
    db.reset()
