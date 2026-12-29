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
    assert provider.usage == {"tokens": 20, "estimated_cost": 0.0002}


@pytest.mark.parametrize(
    ("code", "error"), [(503, ConnectionError), (401, ValueError), (200, ValueError)]
)
def test_bad_response(code: int, error: type[Exception]) -> None:
    provider = Ollama(
        Settings(model="test"), httpx.MockTransport(lambda _: httpx.Response(code, json={}))
    )
    with pytest.raises(error):
        provider.analyze(request_data)
