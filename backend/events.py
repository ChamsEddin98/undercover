"""Live events for the dashboard, kept in a numbered buffer for Server-Sent Events."""

import asyncio
import threading
from collections import deque
from dataclasses import dataclass
from typing import Any

BUFFER_SIZE = 1000


@dataclass
class Event:
    id: int
    type: str
    data: dict[str, Any]


class EventBus:
    """Numbers each event, keeps the latest in a buffer and wakes the listeners.

    Routes publish from FastAPI's thread pool, and each listener waits in the event
    loop, so publishing hands the wake-up to the listener's loop.
    """

    def __init__(self, size: int = BUFFER_SIZE) -> None:
        self._events: deque[Event] = deque(maxlen=size)
        self._next_id = 1
        self._lock = threading.Lock()
        self._waiters: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = set()

    def publish(self, type_: str, data: dict[str, Any]) -> None:
        """Add an event and wake every listener."""
        with self._lock:
            self._events.append(Event(self._next_id, type_, data))
            self._next_id += 1
            waiters = list(self._waiters)
        for loop, waiter in waiters:
            loop.call_soon_threadsafe(waiter.set)

    def since(self, last_id: int) -> list[Event] | None:
        """Return the events after last_id, or None if some have left the buffer."""
        with self._lock:
            if last_id + 1 < self._next_id - len(self._events):
                return None
            return [event for event in self._events if event.id > last_id]

    def last_id(self) -> int:
        """Return the id of the latest event, or 0 when there is none."""
        with self._lock:
            return self._next_id - 1

    async def wait_after(self, last_id: int) -> None:
        """Wait until there is an event after last_id."""
        waiter = (asyncio.get_running_loop(), asyncio.Event())
        with self._lock:
            self._waiters.add(waiter)
            if self._next_id - 1 > last_id:
                waiter[1].set()
        try:
            await waiter[1].wait()
        finally:
            with self._lock:
                self._waiters.discard(waiter)


bus = EventBus()
