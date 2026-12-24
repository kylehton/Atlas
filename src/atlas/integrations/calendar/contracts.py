from datetime import datetime
from typing import Annotated, Final, Protocol
from uuid import UUID

from pydantic import StringConstraints
from pydantic.dataclasses import dataclass

from atlas.shared.field_types import LongText, ShortText

CALENDAR_EVENT_ID_MAX_LENGTH: Final = 1_024
type CalendarEventId = Annotated[
    str,
    StringConstraints(min_length=1, max_length=CALENDAR_EVENT_ID_MAX_LENGTH),
]


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    id: CalendarEventId
    title: ShortText
    starts_at: datetime
    ends_at: datetime
    description: LongText | None = None
    location: ShortText | None = None
    all_day: bool = False


@dataclass(frozen=True, slots=True)
class CalendarEventRequest:
    title: ShortText
    starts_at: datetime
    ends_at: datetime
    description: LongText | None = None
    location: ShortText | None = None


@dataclass(frozen=True, slots=True)
class CalendarEventChange:
    title: ShortText | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    description: LongText | None = None
    location: ShortText | None = None


class CalendarCapability(Protocol):
    def is_available(self, user_id: UUID) -> bool:
        """Return whether one user currently has a usable calendar connection."""

    async def list_events(
        self,
        *,
        user_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        timezone: str,
        limit: int,
    ) -> tuple[CalendarEvent, ...]:
        """Return one user's events overlapping a bounded time range."""

    async def create_event(self, user_id: UUID, request: CalendarEventRequest) -> CalendarEvent:
        """Create and return an event."""

    async def update_event(
        self,
        user_id: UUID,
        event_id: CalendarEventId,
        change: CalendarEventChange,
    ) -> CalendarEvent:
        """Update and return an event."""

    async def delete_event(self, user_id: UUID, event_id: CalendarEventId) -> None:
        """Delete an event."""
