import httpx
import pytest

from automaintainer.analysis import FakeProvider
from automaintainer.domain import Issue
from automaintainer.ollama import Ollama, Settings

request_data = Issue(title="bug", body="subtract should return three")


def test_structured() -> None:
    expected = FakeProvider().analyze(request_data)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1"
        assert b"acceptance_criteria" in request.content
        return httpx.Response(
            200,
            json={
                "message": {"content": expected.model_dump_json()},
                "prompt_eval_count": 5,
                "eval_count": 15,
            },
        )

    provider = Ollama(Settings(model="test", rate_per_million=10), httpx.MockTransport(handler))
    assert provider.analyze(request_data) == expected
    assert provider.usage == {
        "tokens": 20,
        "estimated_cost": 0.0002,
        "input_tokens": 5,
        "output_tokens": 15,
    }


@pytest.mark.parametrize(
    ("code", "error"), [(503, ConnectionError), (401, ValueError), (200, ValueError)]
)
def test_bad_response(code: int, error: type[Exception]) -> None:
    provider = Ollama(
        Settings(model="test"), httpx.MockTransport(lambda _: httpx.Response(code, json={}))
    )
    with pytest.raises(error):
        provider.analyze(request_data)


def test_timeout_and_context_limit() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        assert request.extensions["timeout"]["read"] == 15
        raise httpx.ReadTimeout("local model busy")

    transport = httpx.MockTransport(timeout)
    with pytest.raises(TimeoutError):
        Ollama(Settings(model="test", timeout=15), transport).analyze(request_data)
    with pytest.raises(ValueError, match="Context limit"):
        Ollama(Settings(model="test", max_chars=1), transport).analyze(request_data)


def test_schema_rejection() -> None:
    response = httpx.Response(
        200,
        json={
            "message": {"content": '{"decision":"publish"}'},
            "prompt_eval_count": 8,
            "eval_count": 4,
        },
    )
    provider = Ollama(Settings(model="test"), httpx.MockTransport(lambda _: response))
    with pytest.raises(ValueError):
        provider.analyze(request_data)
    assert provider.usage["tokens"] == 12
