import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from atlas.inference import InferenceCapability, InferenceError, InferenceRequest
from atlas.integrations.calendar import CalendarPeriodRequest

_CALENDAR_TERMS = frozenset(
    {"calendar", "schedule", "event", "events", "appointment", "appointments", "plans"}
)


class _ToolSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Literal["calendar.list_events", "none"]
    period: Literal["today", "tomorrow", "this_week"] | None = None

    @model_validator(mode="after")
    def validate_period(self) -> "_ToolSelection":
        if (self.tool == "calendar.list_events") != (self.period is not None):
            raise ValueError("calendar tool selection must include exactly one supported period")
        return self


class CalendarAgentRouter:
    """Let an inference model select the calendar tool, with a deterministic fallback."""

    def __init__(self, inference: InferenceCapability | None = None) -> None:
        self._inference = inference

    async def select(self, text: str, *, timezone: str) -> CalendarPeriodRequest | None:
        selection = None
        if self._inference is not None:
            selection = await self._model_selection(text)
        if selection is None:
            selection = _deterministic_selection(text)
        if selection is None or selection.tool == "none" or selection.period is None:
            return None
        return CalendarPeriodRequest(period=selection.period, timezone=timezone)

    async def _model_selection(self, text: str) -> _ToolSelection | None:
        inference = self._inference
        if inference is None:
            return None
        prompt = (
            "Select a tool for the user request. Available tools:\n"
            "- calendar.list_events(period): read events for today, tomorrow, or this_week\n"
            "Return JSON only. Use "
            '{"tool":"calendar.list_events","period":"today|tomorrow|this_week"} '
            'or {"tool":"none","period":null}.\n'
            f"User request: {json.dumps(text)}"
        )
        try:
            response = await inference.complete(
                InferenceRequest(
                    task="tool_selection",
                    prompt=prompt,
                    json_schema=_ToolSelection.model_json_schema(),
                )
            )
            return _ToolSelection.model_validate_json(response.text)
        except (InferenceError, LookupError, ValueError, ValidationError):
            return None


def _deterministic_selection(text: str) -> _ToolSelection | None:
    """Keep basic reads available while the self-hosted model is unconfigured."""

    normalized = " ".join(text.casefold().strip().rstrip("?!. ").split())
    words = frozenset(normalized.split())
    if not words.intersection(_CALENDAR_TERMS):
        return None
    if "tomorrow" in words:
        return _ToolSelection(tool="calendar.list_events", period="tomorrow")
    if "this week" in normalized:
        return _ToolSelection(tool="calendar.list_events", period="this_week")
    if "today" in words:
        return _ToolSelection(tool="calendar.list_events", period="today")
    return None
