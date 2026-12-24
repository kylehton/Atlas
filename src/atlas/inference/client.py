import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas.inference.contracts import InferenceError, InferenceRequest, InferenceResponse


class _Message(BaseModel):
    model_config = ConfigDict(extra="ignore")

    content: str = Field(min_length=1, max_length=16_384)


class _Choice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: _Message


class _ChatCompletion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    choices: list[_Choice] = Field(min_length=1, max_length=8)


class LlamaCppInferenceClient:
    """Call llama.cpp's OpenAI-compatible endpoint with bounded structured output."""

    def __init__(
        self,
        base_url: str,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/v1/chat/completions"
        self._client = client or httpx.AsyncClient(timeout=10.0)
        self._owns_client = client is None

    async def complete(self, request: InferenceRequest) -> InferenceResponse:
        payload: dict[str, object] = {
            "model": "atlas",
            "messages": [{"role": "user", "content": request.prompt}],
            "temperature": 0,
            "max_tokens": request.max_tokens,
            "stream": False,
        }
        if request.json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "schema": request.json_schema,
            }
        try:
            response = await self._client.post(self._url, json=payload)
            response.raise_for_status()
            completion = _ChatCompletion.model_validate(response.json())
        except (httpx.HTTPError, ValueError, ValidationError):
            raise InferenceError from None
        return InferenceResponse(text=completion.choices[0].message.content)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
