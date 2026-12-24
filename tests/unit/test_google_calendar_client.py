from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest

from atlas.integrations.calendar import CalendarAuthorizationRequired, GoogleCalendarClient
from atlas.integrations.calendar.google import GOOGLE_CALENDAR_EVENTS_URL
from atlas.integrations.google.contracts import GoogleAccessGrant, GoogleCapabilityName
from atlas.integrations.google.service import CALENDAR_SCOPE


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class StubGoogleCredentials:
    def __init__(self, *, scopes: frozenset[str]) -> None:
        self.scopes = scopes
        self.refreshes: list[UUID] = []

    def capability_available(
        self,
        user_id: UUID,
        capability: GoogleCapabilityName,
    ) -> bool:
        return capability == "calendar" and CALENDAR_SCOPE in self.scopes

    async def refresh_access_token(self, user_id: UUID) -> GoogleAccessGrant:
        self.refreshes.append(user_id)
        return GoogleAccessGrant(
            access_token="short-lived-access",
            scopes=self.scopes,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )


@pytest.mark.anyio
async def test_google_calendar_client_lists_timed_and_all_day_events() -> None:
    requests: list[httpx.Request] = []
    long_event_id = "e" * 1_024

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert str(request.url).startswith(GOOGLE_CALENDAR_EVENTS_URL)
        assert request.headers["Authorization"] == "Bearer short-lived-access"
        assert request.url.params["singleEvents"] == "true"
        assert request.url.params["orderBy"] == "startTime"
        assert request.url.params["timeZone"] == "America/Los_Angeles"
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": long_event_id,
                        "summary": "Dentist",
                        "location": "Downtown",
                        "start": {
                            "dateTime": "2026-03-09T09:00:00",
                            "timeZone": "America/Los_Angeles",
                        },
                        "end": {
                            "dateTime": "2026-03-09T10:00:00",
                            "timeZone": "America/Los_Angeles",
                        },
                    },
                    {
                        "id": "all-day-event",
                        "summary": "Vacation",
                        "start": {"date": "2026-03-09"},
                        "end": {"date": "2026-03-10"},
                    },
                ]
            },
        )

    credentials = StubGoogleCredentials(scopes=frozenset({CALENDAR_SCOPE}))
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        calendar = GoogleCalendarClient(credentials, client=http_client)
        user_id = uuid4()
        events = await calendar.list_events(
            user_id=user_id,
            starts_at=datetime(2026, 3, 9, tzinfo=UTC),
            ends_at=datetime(2026, 3, 10, tzinfo=UTC),
            timezone="America/Los_Angeles",
            limit=20,
        )

    assert credentials.refreshes == [user_id]
    assert [event.id for event in events] == [long_event_id, "all-day-event"]
    assert events[0].title == "Dentist"
    assert events[0].all_day is False
    assert events[0].starts_at.utcoffset() == timedelta(hours=-7)
    assert events[1].all_day is True
    assert len(requests) == 1


@pytest.mark.anyio
async def test_google_calendar_client_requires_calendar_scope() -> None:
    credentials = StubGoogleCredentials(scopes=frozenset())

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: None)) as http_client:
        calendar = GoogleCalendarClient(credentials, client=http_client)
        with pytest.raises(CalendarAuthorizationRequired):
            await calendar.list_events(
                user_id=uuid4(),
                starts_at=datetime(2026, 3, 9, tzinfo=UTC),
                ends_at=datetime(2026, 3, 10, tzinfo=UTC),
                timezone="UTC",
                limit=20,
            )
