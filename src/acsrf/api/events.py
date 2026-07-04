"""Thread-safe event dispatcher for SSE streaming.

Pipeline execution runs in a background thread.  Events are pushed into
a per-thread-id ``asyncio.Queue`` that the SSE route drains.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any


# Global registry: thread_id → list of subscriber queues
_subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)

# Store latest pipeline status per thread_id so new subscribers
# can immediately get the current state without waiting for the next event.
_latest_status: dict[str, dict[str, Any]] = {}


def push_event(thread_id: str, event: dict[str, Any]) -> None:
    """Push an event to all subscribers of a given pipeline run.

    Called from the *synchronous* worker thread via ``loop.call_soon_threadsafe``.
    """
    _latest_status[thread_id] = event
    for queue in _subscribers.get(thread_id, []):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            pass  # Drop if consumer is too slow


async def subscribe(thread_id: str) -> asyncio.Queue:
    """Create a new subscriber queue for a pipeline run."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=256)
    _subscribers[thread_id].append(queue)

    # Send the latest known status immediately so the UI catches up
    latest = _latest_status.get(thread_id)
    if latest:
        await queue.put(latest)

    return queue


def unsubscribe(thread_id: str, queue: asyncio.Queue) -> None:
    """Remove a subscriber queue."""
    subs = _subscribers.get(thread_id, [])
    if queue in subs:
        subs.remove(queue)
    if not subs:
        _subscribers.pop(thread_id, None)


def cleanup(thread_id: str) -> None:
    """Remove all subscribers and cached status for a completed run."""
    _subscribers.pop(thread_id, None)
    _latest_status.pop(thread_id, None)
