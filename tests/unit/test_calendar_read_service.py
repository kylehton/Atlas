from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from atlas.agent.calendar_router import CalendarAgentRouter
from atlas.inference import InMemoryInference
from atlas.integrations.calendar import (
    CalendarEvent,
    CalendarPeriodRequest,
    CalendarReadRequest,
    CalendarReadResult,
    CalendarReadService,
    InMemoryCalendar,
    format_calendar_read_result,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _calendar_event(index: int, *, long_text: bool = False) -> CalendarEvent:
    starts_at = datetime(2026, 3, 9, 9, tzinfo=UTC) + timedelta(hours=index)
    return CalendarEvent(
        id=f"event-{index}",
        title=("T" * 256 if long_text else f"Event {index}"),
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=30),
        location="L" * 256 if long_text else None,
    )


@pytest.mark.anyio
async def test_calendar_read_tool_uses_user_timezone_for_tomorrow() -> None:
    calendar = InMemoryCalendar(
        [
            CalendarEvent(
                id="dentist",
                title="Dentist",
                starts_at=datetime(2026, 3, 9, 16, tzinfo=UTC),
                ends_at=datetime(2026, 3, 9, 17, tzinfo=UTC),
                location="Downtown",
            ),
            CalendarEvent(
                id="outside-window",
                title="Later event",
                starts_at=datetime(2026, 3, 10, 16, tzinfo=UTC),
                ends_at=datetime(2026, 3, 10, 17, tzinfo=UTC),
            ),
        ]
    )
    service = CalendarReadService(
        calendar,
        clock=lambda: datetime(2026, 3, 8, 18, tzinfo=UTC),
    )
    period = CalendarPeriodRequest(
        period="tomorrow",
        timezone="America/Los_Angeles",
    )

    result = await service.execute(
        user_id=uuid4(),
        request=service.resolve_period(period),
        period=period.period,
    )

    assert [event.id for event in result.events] == ["dentist"]
    assert format_calendar_read_result(result) == (
        "Your calendar tomorrow:\n• 9:00 AM–10:00 AM — Dentist · Downtown"
    )


@pytest.mark.anyio
async def test_calendar_read_tool_formats_all_day_and_empty_events() -> None:
    calendar = InMemoryCalendar(
        [
            CalendarEvent(
                id="weekly-review",
                title="Weekly review",
                starts_at=datetime(2026, 10, 21, tzinfo=UTC),
                ends_at=datetime(2026, 10, 22, tzinfo=UTC),
                all_day=True,
            )
        ]
    )
    service = CalendarReadService(
        calendar,
        clock=lambda: datetime(2026, 10, 25, 12, tzinfo=UTC),
    )
    user_id = uuid4()
    today_period = CalendarPeriodRequest(period="today", timezone="UTC")
    week_period = CalendarPeriodRequest(period="this_week", timezone="UTC")

    today = await service.execute(
        user_id=user_id,
        request=service.resolve_period(today_period),
        period=today_period.period,
    )
    this_week = await service.execute(
        user_id=user_id,
        request=service.resolve_period(week_period),
        period=week_period.period,
    )

    assert format_calendar_read_result(today) == "You have no calendar events today."
    assert format_calendar_read_result(this_week) == (
        "Your calendar this week:\n• Wed all day — Weekly review"
    )


@pytest.mark.anyio
async def test_calendar_read_reports_provider_limit_truncation() -> None:
    service = CalendarReadService(InMemoryCalendar(_calendar_event(i) for i in range(21)))
    period = CalendarPeriodRequest(period="tomorrow", timezone="UTC")

    result = await service.execute(
        user_id=uuid4(),
        request=CalendarReadRequest(
            starts_at=datetime(2026, 3, 9, tzinfo=UTC),
            ends_at=datetime(2026, 3, 11, tzinfo=UTC),
            timezone="UTC",
            limit=20,
        ),
        period=period.period,
    )

    assert len(result.events) == 20
    assert result.has_more is True
    assert format_calendar_read_result(result).endswith("• Additional events were omitted.")


def test_calendar_reply_is_bounded_when_event_text_is_long() -> None:
    request = CalendarReadRequest(
        starts_at=datetime(2026, 3, 9, tzinfo=UTC),
        ends_at=datetime(2026, 3, 10, tzinfo=UTC),
        timezone="UTC",
    )
    result = CalendarReadResult(
        request=request,
        period="today",
        events=tuple(_calendar_event(i, long_text=True) for i in range(4)),
    )

    message = format_calendar_read_result(result)

    assert len(message) <= 2_000
    assert message.endswith("• Additional events were omitted.")


@pytest.mark.anyio
async def test_model_selects_calendar_tool_from_language_without_calendar_keywords() -> None:
    inference = InMemoryInference(
        {},
        default_response=('{"tool":"calendar.list_events","period":"today"}'),
    )
    router = CalendarAgentRouter(inference)

    selection = await router.select(
        "What does my morning look like?",
        timezone="America/Los_Angeles",
    )

    assert selection == CalendarPeriodRequest(
        period="today",
        timezone="America/Los_Angeles",
    )
    assert inference.requests[0].task == "tool_selection"


@pytest.mark.anyio
async def test_calendar_router_has_safe_deterministic_fallback() -> None:
    router = CalendarAgentRouter()

    assert await router.select(
        "What does my schedule look like tomorrow?",
        timezone="America/Los_Angeles",
    ) == CalendarPeriodRequest(period="tomorrow", timezone="America/Los_Angeles")
    assert await router.select("Any appointments this week?", timezone="UTC") == (
        CalendarPeriodRequest(period="this_week", timezone="UTC")
    )
    assert await router.select("Tell me a joke", timezone="UTC") is None
