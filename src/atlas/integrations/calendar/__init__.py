"""Calendar capability."""

from atlas.integrations.calendar.contracts import (
    CalendarCapability,
    CalendarEvent,
    CalendarEventChange,
    CalendarEventId,
    CalendarEventRequest,
)
from atlas.integrations.calendar.google import (
    CalendarAuthorizationRequired,
    CalendarProviderError,
    GoogleCalendarClient,
)
from atlas.integrations.calendar.memory import InMemoryCalendar
from atlas.integrations.calendar.service import (
    CalendarPeriod,
    CalendarPeriodRequest,
    CalendarReadRequest,
    CalendarReadResult,
    CalendarReadService,
    format_calendar_read_result,
)

__all__ = [
    "CalendarCapability",
    "CalendarEvent",
    "CalendarEventChange",
    "CalendarEventId",
    "CalendarEventRequest",
    "CalendarPeriod",
    "CalendarPeriodRequest",
    "CalendarAuthorizationRequired",
    "CalendarProviderError",
    "CalendarReadRequest",
    "CalendarReadResult",
    "CalendarReadService",
    "GoogleCalendarClient",
    "InMemoryCalendar",
    "format_calendar_read_result",
]
