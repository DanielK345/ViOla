"""Fan-out of queue changes to operator consoles.

Polling the queue every three seconds meant an operator learned about a waiting customer between zero and
three seconds late, on top of everything the customer had already waited through. This is the push side.

What to do with a console that cannot keep up is the part worth naming. Dropping an update silently is the
one unacceptable answer: a lost ``queue.updated`` means an operator never sees a customer who is waiting,
and nothing would say so. A subscription that overflows is therefore not patched with partial data. It is
marked stale and its next delivery is a complete snapshot. Falling behind costs bandwidth, never a customer.

The hub lives in one process. Running more than one backend process needs a shared bus (for instance
Postgres LISTEN/NOTIFY) behind ``publish_queue``; consoles on another process would otherwise miss updates
until their next resync.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

#: Updates buffered per console. A handoff is a human-paced event; anything near this means the socket is
#: not draining at all.
MAX_PENDING = 64


@dataclass(frozen=True, slots=True)
class QueueChanged:
    entry: Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class PresenceChanged:
    pass


HubEvent = QueueChanged | PresenceChanged


@dataclass(slots=True, eq=False)
class Subscription:
    """One console's view of the stream. ``eq=False`` keeps identity hashing so the hub can hold a set."""

    operator_id: str
    events: asyncio.Queue[HubEvent] = field(default_factory=lambda: asyncio.Queue(maxsize=MAX_PENDING))
    stale: bool = False

    def offer(self, event: HubEvent) -> None:
        try:
            self.events.put_nowait(event)
        except asyncio.QueueFull:
            self.stale = True

    def take_stale(self) -> bool:
        was, self.stale = self.stale, False
        return was

    def supersede(self) -> int:
        """Drop everything buffered, because a full snapshot is about to be sent.

        Anything still queued predates it, and delivering it afterwards would walk the reader backwards:
        a call the snapshot shows as accepted reverting to pending because a stale update arrived last.
        """
        dropped = 0
        while not self.events.empty():
            try:
                self.events.get_nowait()
            except asyncio.QueueEmpty:  # pragma: no cover - single-threaded loop
                break
            dropped += 1
        return dropped


class HitlHub:
    def __init__(self) -> None:
        self._subscriptions: set[Subscription] = set()
        #: Operators who pressed "Tạm nghỉ". Keyed by person, not by socket: pausing in one tab pauses them.
        self._on_break: set[str] = set()

    def subscribe(self, operator_id: str) -> Subscription:
        subscription = Subscription(operator_id=operator_id)
        self._subscriptions.add(subscription)
        self._announce_presence()
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        self._subscriptions.discard(subscription)
        operator = subscription.operator_id
        # A break lasts as long as the console does. Left behind it would silently pause the operator on
        # their next shift.
        if not self._has_console(operator):
            self._on_break.discard(operator)
        self._announce_presence()

    def _has_console(self, operator_id: str) -> bool:
        return any(subscription.operator_id == operator_id for subscription in self._subscriptions)

    def _operators(self) -> set[str]:
        return {subscription.operator_id for subscription in self._subscriptions}

    @property
    def operators_on_duty(self) -> int:
        """Distinct people with a console open, not sockets: one operator with two tabs is one person."""
        return len(self._operators())

    @property
    def operators_available(self) -> int:
        """On duty and not paused: the ones who can actually pick up. This, not on-duty, decides whether to
        promise a customer a human. An office where everyone stepped away answers no faster than an empty one."""
        return len(self._operators() - self._on_break)

    def availability(self) -> dict[str, int]:
        return {
            "operators_on_duty": self.operators_on_duty,
            "operators_available": self.operators_available,
            "operators_on_break": len(self._operators() & self._on_break),
        }

    def set_break(self, operator_id: str, on_break: bool) -> None:
        if on_break:
            self._on_break.add(operator_id)
        else:
            self._on_break.discard(operator_id)
        self._announce_presence()

    def is_on_break(self, operator_id: str) -> bool:
        return operator_id in self._on_break

    def publish_queue(self, entry: Mapping[str, Any]) -> None:
        for subscription in self._subscriptions:
            subscription.offer(QueueChanged(entry=entry))
        self._warn_if_behind("queue")

    def _announce_presence(self) -> None:
        for subscription in self._subscriptions:
            subscription.offer(PresenceChanged())

    def _warn_if_behind(self, stream: str) -> None:
        behind = sum(1 for subscription in self._subscriptions if subscription.stale)
        if behind:
            logger.warning("hitl.console_behind stream=%s consoles=%d", stream, behind)


_hub = HitlHub()


def get_hub() -> HitlHub:
    return _hub
