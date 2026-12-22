import json

import pytest
from anthropic import Anthropic

import parser
from parser import ParserError, demo_rules, example_text, parse_rules

try:
    import httpx2 as httpx
except ImportError:
    import httpx


def test_demo_offline(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for i in range(3):
        assert example_text(i)
        rules = demo_rules(i)
        assert sum(c.weight for c in rules.components) == 100
        assert all(c.current_score is None for c in rules.components)
    assert demo_rules(1).components[-1].min_required == 4
    assert demo_rules(2).rounding is None
    assert demo_rules(2).ambiguities


def test_no_text_or_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ParserError, match="Вставьте"):
        parse_rules(" ")
    with pytest.raises(ParserError, match="ключ"):
        parse_rules(example_text(1))


@pytest.fixture
def local_api(monkeypatch):
    """Настоящий SDK с подменой только транспорта, сеть недоступна."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "local-test")
    monkeypatch.setenv("ANTHROPIC_MODEL", "test-model")
    response = {"data": demo_rules(2).model_dump(mode="json"), "stop": "end_turn"}

    def send(request):
        payload = json.loads(request.content)
        assert payload["model"] == "test-model"
        assert payload["messages"] == [{"role": "user", "content": example_text(2)}]
        schema = payload["output_config"]["format"]
        assert schema["type"] == "json_schema"
        assert "components" in schema["schema"]["properties"]
        assert "current_score" in payload["system"]
        assert "target" not in payload and "scores" not in payload
        if response["stop"] == "error":
            return httpx.Response(
                401,
                json={
                    "type": "error",
                    "error": {"type": "authentication_error", "message": "local-test"},
                },
            )
        return httpx.Response(
            200,
            json={
                "id": "msg_local",
                "model": "test-model",
                "type": "message",
                "role": "assistant",
                "stop_reason": response["stop"],
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": [{"type": "text", "text": json.dumps(response["data"])}],
            },
        )

    def client(**kwargs):
        assert kwargs["api_key"] == "local-test"
        transport = httpx.MockTransport(send)
        return Anthropic(http_client=httpx.Client(transport=transport, trust_env=False), **kwargs)

    monkeypatch.setattr(parser, "Anthropic", client)
    return response


def test_structured_response(local_api):
    local_api["data"]["ambiguities"] = []
    local_api["data"]["components"][0]["current_score"] = "10"
    draft = parse_rules(example_text(2))
    assert [c.weight for c in draft.components] == [25, 25, 50]
    assert draft.components[0].current_score is None
    assert any("округл" in q for q in draft.ambiguities)


def test_missing_threshold_and_weight(local_api):
    c = local_api["data"]["components"][2]
    c.update(weight=None, is_blocking=True, min_required=None)
    draft = parse_rules(example_text(2))
    assert draft.components[2].weight is None
    assert any("минимальный" in q for q in draft.ambiguities)
    assert any("вес" in q for q in draft.ambiguities)


def test_truncated_output(local_api):
    local_api["stop"] = "max_tokens"
    with pytest.raises(ParserError):
        parse_rules(example_text(2))


def test_api_error_does_not_expose_key(local_api):
    local_api["stop"] = "error"
    with pytest.raises(ParserError) as error:
        parse_rules(example_text(2))
    assert "local-test" not in str(error.value)


def test_unknown_fields_refused(local_api):
    local_api["data"]["final_grade"] = "9"
    with pytest.raises(ParserError):
        parse_rules(example_text(2))
