import json

import httpx
import pytest

from app.core.errors import AppError
from app.providers.llm import OpenAICompatibleLLM
from app.services.structured import generate_validated
from tests.fakes import FakeLLM

API_KEY = "sk-test-secret"
PROVIDER_BODY_SECRET = "provider-internal-detail"


def completion(content: str) -> dict:
    return {
        "id": "cmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "openai/gpt-oss-120b",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46},
    }


def make_llm(handler, **kwargs) -> OpenAICompatibleLLM:
    return OpenAICompatibleLLM(
        base_url="https://llm.test/v1",
        api_key=API_KEY,
        model="openai/gpt-oss-120b",
        timeout_s=5,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        **kwargs,
    )


def test_success_maps_usage_and_sends_json_mode():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json=completion('{"ok": 1}'))

    result = make_llm(handler, reasoning_effort="low").generate(
        [{"role": "user", "content": "hi"}], max_tokens=100
    )
    assert (result.content, result.model_id) == ('{"ok": 1}', "openai/gpt-oss-120b")
    assert (result.input_tokens, result.output_tokens) == (12, 34)
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["reasoning_effort"] == "low"
    assert sent["max_completion_tokens"] == 100


def test_reasoning_effort_omitted_when_unset():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json=completion("{}"))

    make_llm(handler).generate([{"role": "user", "content": "hi"}], max_tokens=10)
    assert "reasoning_effort" not in sent


@pytest.mark.parametrize(
    ("status", "code", "http_status"),
    [
        (401, "PROVIDER_AUTH_FAILED", 503),
        (403, "PROVIDER_AUTH_FAILED", 503),
        (429, "PROVIDER_RATE_LIMITED", 429),
        (500, "PROVIDER_ERROR", 502),
    ],
)
def test_errors_mapped_without_leaking(status, code, http_status):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": PROVIDER_BODY_SECRET}})

    with pytest.raises(AppError) as exc:
        make_llm(handler).generate([{"role": "user", "content": "hi"}], max_tokens=10)
    assert (exc.value.code, exc.value.status) == (code, http_status)
    assert API_KEY not in exc.value.message and PROVIDER_BODY_SECRET not in exc.value.message


def test_timeout_mapped():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AppError) as exc:
        make_llm(handler).generate([{"role": "user", "content": "hi"}], max_tokens=10)
    assert (exc.value.code, exc.value.status, exc.value.retryable) == (
        "PROVIDER_TIMEOUT",
        504,
        True,
    )


def parse_ok(raw: str) -> dict:
    data = json.loads(raw)
    if "ok" not in data:
        raise ValueError("missing ok")
    return data


def test_repair_once_then_succeed():
    llm = FakeLLM(["bad", '{"ok": 1}'])
    value, result = generate_validated(llm, [{"role": "user", "content": "q"}], 50, parse_ok)
    assert value == {"ok": 1} and len(llm.calls) == 2
    repair_turn = llm.calls[1]
    assert repair_turn[-2] == {"role": "assistant", "content": "bad"}
    assert "invalid" in repair_turn[-1]["content"]


def test_repair_exhausted():
    llm = FakeLLM(["bad", "still bad"])
    with pytest.raises(AppError) as exc:
        generate_validated(llm, [{"role": "user", "content": "q"}], 50, parse_ok)
    assert exc.value.code == "INVALID_MODEL_OUTPUT" and exc.value.status == 502
    assert len(llm.calls) == 2


def test_build_llm_only_with_key(tmp_path):
    from app.core.container import build_llm
    from tests.conftest import make_settings

    assert build_llm(make_settings(tmp_path)) is None
    llm = build_llm(make_settings(tmp_path, llm_api_key=API_KEY))
    assert isinstance(llm, OpenAICompatibleLLM) and llm.model_id == "gpt-6.1-terra"


def test_default_providers_are_openai(tmp_path):
    from tests.conftest import make_settings

    s = make_settings(tmp_path)
    assert s.llm_base_url == s.transcription_base_url == "https://api.openai.com/v1"
    # whisper-1 is the OpenAI speech model that returns timestamped verbose_json segments.
    assert (s.llm_model, s.transcription_model) == ("gpt-6.1-terra", "whisper-1")
