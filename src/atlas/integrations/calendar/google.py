from __future__ import annotations

from datetime import date as Date
from datetime import datetime, time
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas.integrations.calendar.contracts import (
    CALENDAR_EVENT_ID_MAX_LENGTH,
    CalendarEvent,
    CalendarEventChange,
    CalendarEventId,
    CalendarEventRequest,
)
from atlas.integrations.google.contracts import GoogleAccessGrant, GoogleCapabilityName
from atlas.integrations.google.service import CALENDAR_SCOPE

GOOGLE_CALENDAR_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


class CalendarProviderError(RuntimeError):
    """Represent a sanitized Calendar provider or response failure."""


class CalendarAuthorizationRequired(PermissionError):
    """Indicate that the user must connect or reauthorize Google Calendar."""


class GoogleCalendarCredentials(Protocol):
    def capability_available(
        self,
        user_id: UUID,
        capability: GoogleCapabilityName,
    ) -> bool:
        """Return whether one Google capability is currently usable."""

    async def refresh_access_token(self, user_id: UUID) -> GoogleAccessGrant:
        """Return a short-lived access grant without persisting it."""


class _GoogleEventTime(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    date_time: datetime | None = Field(default=None, alias="dateTime")
    date: Date | None = None
    time_zone: str | None = Field(default=None, alias="timeZone", max_length=64)


class _GoogleEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1, max_length=CALENDAR_EVENT_ID_MAX_LENGTH)
    status: str = Field(default="confirmed", max_length=32)
    summary: str = Field(default="(Busy)", max_length=4_096)
    location: str | None = Field(default=None, max_length=4_096)
    start: _GoogleEventTime
    end: _GoogleEventTime


class _GoogleEventsResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    items: list[_GoogleEvent] = Field(default_factory=list, max_length=2_500)
    next_page_token: str | None = Field(default=None, alias="nextPageToken", max_length=4_096)


class GoogleCalendarClient:
    """Read Google Calendar on demand with a user's short-lived access token."""

    def __init__(
        self,
        connections: GoogleCalendarCredentials,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._connections = connections
        self._client = client or httpx.AsyncClient(timeout=10.0)
        self._owns_client = client is None

    def is_available(self, user_id: UUID) -> bool:
        return self._connections.capability_available(user_id, "calendar")

    async def list_events(
        self,
        *,
        user_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        timezone: str,
        limit: int,
    ) -> tuple[CalendarEvent, ...]:
        grant = await self._connections.refresh_access_token(user_id)
        if CALENDAR_SCOPE not in grant.scopes:
            raise CalendarAuthorizationRequired

        events: list[CalendarEvent] = []
        page_token: str | None = None
        seen_page_tokens: set[str] = set()
        page_count = 0
        zone = ZoneInfo(timezone)
        while len(events) < limit:
            page_count += 1
            if page_count > 10:
                raise CalendarProviderError
            parameters: dict[str, str | int] = {
                "timeMin": starts_at.isoformat(),
                "timeMax": ends_at.isoformat(),
                "timeZone": timezone,
                "singleEvents": "true",
                "showDeleted": "false",
                "orderBy": "startTime",
                "maxResults": limit - len(events),
                "fields": (
                    "items(id,status,summary,location,"
                    "start(date,dateTime,timeZone),end(date,dateTime,timeZone)),nextPageToken"
                ),
            }
            if page_token is not None:
                parameters["pageToken"] = page_token
            page = await self._request_page(grant.access_token, parameters)
            events.extend(
                _calendar_event(item, zone=zone)
                for item in page.items
                if item.status != "cancelled"
            )
            page_token = page.next_page_token
            if page_token is None:
                break
            if page_token in seen_page_tokens:
                raise CalendarProviderError
            seen_page_tokens.add(page_token)
        return tuple(events[:limit])

    async def create_event(
        self,
        user_id: UUID,
        request: CalendarEventRequest,
    ) -> CalendarEvent:
        del user_id, request
        raise NotImplementedError("calendar mutations are implemented in checkpoint 14")

    async def update_event(
        self,
        user_id: UUID,
        event_id: CalendarEventId,
        change: CalendarEventChange,
    ) -> CalendarEvent:
        del user_id, event_id, change
        raise NotImplementedError("calendar mutations are implemented in checkpoint 14")

    async def delete_event(self, user_id: UUID, event_id: CalendarEventId) -> None:
        del user_id, event_id
        raise NotImplementedError("calendar mutations are implemented in checkpoint 14")

    async def _request_page(
        self,
        access_token: str,
        parameters: dict[str, str | int],
    ) -> _GoogleEventsResponse:
        try:
            response = await self._client.get(
                GOOGLE_CALENDAR_EVENTS_URL,
                params=parameters,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if response.status_code == 401:
                raise CalendarAuthorizationRequired
            response.raise_for_status()
            return _GoogleEventsResponse.model_validate(response.json())
        except CalendarAuthorizationRequired:
            raise
        except (httpx.HTTPError, ValueError, ValidationError):
            raise CalendarProviderError from None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _calendar_event(event: _GoogleEvent, *, zone: ZoneInfo) -> CalendarEvent:
    if event.start.date_time is not None and event.end.date_time is not None:
        starts_at = _aware_event_time(event.start)
        ends_at = _aware_event_time(event.end)
        all_day = False
    elif event.start.date is not None and event.end.date is not None:
        starts_at = datetime.combine(event.start.date, time.min, tzinfo=zone)
        ends_at = datetime.combine(event.end.date, time.min, tzinfo=zone)
        all_day = True
    else:
        raise CalendarProviderError
    if ends_at <= starts_at:
        raise CalendarProviderError
    return CalendarEvent(
        id=event.id,
        title=event.summary[:256],
        starts_at=starts_at,
        ends_at=ends_at,
        location=event.location[:256] if event.location is not None else None,
        all_day=all_day,
    )


def _aware_event_time(value: _GoogleEventTime) -> datetime:
    assert value.date_time is not None
    if value.date_time.tzinfo is not None:
        return value.date_time
    if value.time_zone is None:
        raise CalendarProviderError
    try:
        zone = ZoneInfo(value.time_zone)
    except ZoneInfoNotFoundError:
        raise CalendarProviderError from None
    return value.date_time.replace(tzinfo=zone)
