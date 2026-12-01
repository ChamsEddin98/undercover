import asyncio
import threading

import pytest
from starlette.requests import Request

from backend import events, main
from backend.main import stream_events


def request(last_event_id: str | None = None) -> Request:
    headers = [(b"last-event-id", last_event_id.encode())] if last_event_id else []
    return Request({"type": "http", "headers": headers})


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_since_returns_missed_events():
    bus = events.EventBus(size=3)
    for n in range(5):
        bus.publish("claim_updated", {"n": n})
    assert bus.last_id() == 5
    assert [e.id for e in bus.since(3) or []] == [4, 5]
    assert bus.since(5) == []
    assert bus.since(2) is not None
    assert bus.since(1) is None


@pytest.mark.anyio
async def test_stream_sends_new_events_published_from_another_thread():
    stream = aiter(stream_events(request()))
    assert (await anext(stream)).comment == "connected"
    threading.Timer(0.05, events.bus.publish, ["step_added", {"name": "a"}]).start()
    event = await asyncio.wait_for(anext(stream), timeout=2)
    assert (event.event, event.data, event.id) == ("step_added", {"name": "a"}, "1")


@pytest.mark.anyio
async def test_stream_resends_what_a_reconnecting_client_missed():
    for n in range(3):
        events.bus.publish("claim_updated", {"n": n})
    stream = aiter(stream_events(request("1")))
    await anext(stream)
    assert [(await anext(stream)).id for _ in range(2)] == ["2", "3"]


@pytest.mark.anyio
async def test_stream_asks_for_a_reload_when_the_gap_is_too_old(monkeypatch):
    monkeypatch.setattr(events, "bus", events.EventBus(size=2))
    for n in range(5):
        events.bus.publish("claim_updated", {"n": n})
    stream = aiter(stream_events(request("1")))
    await anext(stream)
    reload = await anext(stream)
    assert (reload.event, reload.id) == ("reload", "5")


@pytest.mark.anyio
async def test_a_new_client_starts_from_now():
    events.bus.publish("claim_updated", {"n": 0})
    stream = aiter(stream_events(request()))
    await anext(stream)
    events.bus.publish("claim_updated", {"n": 1})
    event = await asyncio.wait_for(anext(stream), timeout=2)
    assert event.data == {"n": 1}


def test_an_id_from_before_a_restart_means_reload():
    bus = events.EventBus(first_id=1000)
    assert bus.last_id() == 999
    assert bus.since(999) == []
    assert bus.since(5) is None
    assert bus.since(1500) is None
    bus.publish("claim_updated", {})
    assert [e.id for e in bus.since(999) or []] == [1000]


@pytest.mark.anyio
async def test_an_idle_stream_sends_a_ping(monkeypatch):
    monkeypatch.setattr(main, "PING_SECONDS", 0.05)
    stream = aiter(stream_events(request()))
    await anext(stream)
    ping = await asyncio.wait_for(anext(stream), timeout=2)
    assert ping.event == "ping"
