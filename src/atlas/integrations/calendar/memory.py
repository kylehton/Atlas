from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from atlas.integrations.calendar.contracts import (
    CalendarEvent,
    CalendarEventChange,
    CalendarEventId,
    CalendarEventRequest,
)


class InMemoryCalendar:
    """Store calendar events in memory with stable IDs for local use and tests."""

    def __init__(self, events: Iterable[CalendarEvent] = ()) -> None:
        self._events = {event.id: event for event in events}
        self._next_id = 1

    def is_available(self, user_id: UUID) -> bool:
        del user_id
        return True

    async def list_events(
        self,
        *,
        user_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        timezone: str,
        limit: int,
    ) -> tuple[CalendarEvent, ...]:
        """Return overlapping events ordered by start time, then ID."""

        del user_id, timezone
        self._validate_window(starts_at, ends_at)
        if limit <= 0:
            raise ValueError("calendar event limit must be positive")
        matching = (
            event
            for event in self._events.values()
            if event.starts_at < ends_at and event.ends_at > starts_at
        )
        return tuple(sorted(matching, key=lambda event: (event.starts_at, event.id)))[:limit]

    async def create_event(self, user_id: UUID, request: CalendarEventRequest) -> CalendarEvent:
        del user_id
        self._validate_window(request.starts_at, request.ends_at)
        event = CalendarEvent(
            id=self._take_id(),
            title=request.title,
            starts_at=request.starts_at,
            ends_at=request.ends_at,
            description=request.description,
            location=request.location,
        )
        self._events[event.id] = event
        return event

    async def update_event(
        self,
        user_id: UUID,
        event_id: CalendarEventId,
        change: CalendarEventChange,
    ) -> CalendarEvent:
        """Apply supplied fields to an existing event and revalidate its time range."""

        del user_id
        current = self._events[event_id]
        event = replace(
            current,
            title=change.title if change.title is not None else current.title,
            starts_at=change.starts_at if change.starts_at is not None else current.starts_at,
            ends_at=change.ends_at if change.ends_at is not None else current.ends_at,
            description=(
                change.description if change.description is not None else current.description
            ),
            location=change.location if change.location is not None else current.location,
        )
        self._validate_window(event.starts_at, event.ends_at)
        self._events[event_id] = event
        return event

    async def delete_event(self, user_id: UUID, event_id: CalendarEventId) -> None:
        del user_id
        del self._events[event_id]

    def _take_id(self) -> CalendarEventId:
        """Return the next deterministic ID without colliding with seeded events."""

        while (event_id := f"calendar-{self._next_id}") in self._events:
            self._next_id += 1
        self._next_id += 1
        return event_id

    @staticmethod
    def _validate_window(starts_at: datetime, ends_at: datetime) -> None:
        """Reject an event whose end is not later than its start."""

        if ends_at <= starts_at:
            raise ValueError("calendar event must end after it starts")
