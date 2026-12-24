from urllib.parse import urlparse

import httpx
import pytest

from atlas.inference import InferenceRequest, LlamaCppInferenceClient


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_llama_cpp_client_requests_schema_constrained_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert urlparse(str(request.url)).path == "/v1/chat/completions"
        payload = request.read()
        assert b'"temperature":0' in payload
        assert b'"type":"json_schema"' in payload
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": ('{"tool":"calendar.list_events","period":"tomorrow"}')
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        inference = LlamaCppInferenceClient("http://model.test", client=http_client)
        response = await inference.complete(
            InferenceRequest(
                task="tool_selection",
                prompt="Select a tool",
                json_schema={"type": "object"},
            )
        )

    assert response.text == '{"tool":"calendar.list_events","period":"tomorrow"}'
