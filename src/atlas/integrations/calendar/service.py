from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from atlas.integrations.calendar.contracts import CalendarCapability, CalendarEvent
from atlas.shared.field_types import LONG_TEXT_MAX_LENGTH

type CalendarPeriod = Literal["today", "tomorrow", "this_week"]
type Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True)
class CalendarPeriodRequest:
    """A relative period selected from natural language by the agent."""

    period: CalendarPeriod
    timezone: str


@dataclass(frozen=True, slots=True)
class CalendarReadRequest:
    """Exact, validated arguments passed to the provider-neutral calendar tool."""

    starts_at: datetime
    ends_at: datetime
    timezone: str
    limit: int = 20


@dataclass(frozen=True, slots=True)
class CalendarReadResult:
    request: CalendarReadRequest
    period: CalendarPeriod | None
    events: tuple[CalendarEvent, ...]
    has_more: bool = False


class CalendarReadService:
    """Resolve safe time ranges and execute user-scoped calendar reads."""

    tool_name = "calendar.list_events"

    def __init__(self, calendar: CalendarCapability, *, clock: Clock | None = None) -> None:
        self._calendar = calendar
        self._clock = clock or (lambda: datetime.now(UTC))

    def is_available(self, user_id: UUID) -> bool:
        return self._calendar.is_available(user_id)

    def resolve_period(self, request: CalendarPeriodRequest) -> CalendarReadRequest:
        zone = ZoneInfo(request.timezone)
        starts_at, ends_at = _calendar_window(
            request.period,
            now=self._clock(),
            zone=zone,
        )
        return CalendarReadRequest(
            starts_at=starts_at,
            ends_at=ends_at,
            timezone=request.timezone,
        )

    async def execute(
        self,
        *,
        user_id: UUID,
        request: CalendarReadRequest,
        period: CalendarPeriod | None = None,
    ) -> CalendarReadResult:
        _validate_request(request)
        events = await self._calendar.list_events(
            user_id=user_id,
            starts_at=request.starts_at,
            ends_at=request.ends_at,
            timezone=request.timezone,
            limit=request.limit + 1,
        )
        return CalendarReadResult(
            request=request,
            period=period,
            events=events[: request.limit],
            has_more=len(events) > request.limit,
        )


def format_calendar_read_result(result: CalendarReadResult) -> str:
    """Render structured tool output for Telegram without storing provider data."""

    zone = ZoneInfo(result.request.timezone)
    label = (
        {"today": "today", "tomorrow": "tomorrow", "this_week": "this week"}[result.period]
        if result.period is not None
        else "for that time"
    )
    if not result.events:
        return f"You have no calendar events {label}."

    lines = [f"Your calendar {label}:"]
    omitted = result.has_more
    for event in result.events:
        starts_at = event.starts_at.astimezone(zone)
        ends_at = event.ends_at.astimezone(zone)
        if event.all_day:
            when = (
                f"{starts_at.strftime('%a')} all day" if result.period == "this_week" else "All day"
            )
        elif result.period == "this_week":
            when = f"{starts_at.strftime('%a')} {_format_time(starts_at)}–{_format_time(ends_at)}"
        else:
            when = f"{_format_time(starts_at)}–{_format_time(ends_at)}"
        title = _single_line(event.title)
        location = f" · {_single_line(event.location)}" if event.location is not None else ""
        event_line = f"• {when} — {title}{location}"
        if len("\n".join((*lines, event_line))) > LONG_TEXT_MAX_LENGTH:
            omitted = True
            break
        lines.append(event_line)

    if omitted:
        omission_line = "• Additional events were omitted."
        while len("\n".join((*lines, omission_line))) > LONG_TEXT_MAX_LENGTH and len(lines) > 1:
            lines.pop()
        lines.append(omission_line)
    return "\n".join(lines)


def _validate_request(request: CalendarReadRequest) -> None:
    ZoneInfo(request.timezone)
    if request.starts_at.tzinfo is None or request.ends_at.tzinfo is None:
        raise ValueError("calendar read boundaries must be timezone-aware")
    if request.ends_at <= request.starts_at:
        raise ValueError("calendar read end must be later than its start")
    if not 1 <= request.limit <= 100:
        raise ValueError("calendar event limit must be between 1 and 100")


def _calendar_window(
    period: CalendarPeriod,
    *,
    now: datetime,
    zone: ZoneInfo,
) -> tuple[datetime, datetime]:
    local_date = now.astimezone(zone).date()
    if period == "tomorrow":
        starts_on = local_date + timedelta(days=1)
        ends_on = starts_on + timedelta(days=1)
    elif period == "this_week":
        starts_on = local_date - timedelta(days=local_date.weekday())
        ends_on = starts_on + timedelta(days=7)
    else:
        starts_on = local_date
        ends_on = starts_on + timedelta(days=1)
    return _local_midnight(starts_on, zone), _local_midnight(ends_on, zone)


def _local_midnight(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=zone)


def _format_time(value: datetime) -> str:
    return value.strftime("%I:%M %p").lstrip("0")


def _single_line(value: str) -> str:
    return " ".join(value.split())
