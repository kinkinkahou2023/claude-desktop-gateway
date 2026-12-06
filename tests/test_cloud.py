"""协议转换测试：Anthropic <-> OpenAI。

运行：python tests/test_cloud.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from claude_desktop_gateway import cloudgw  # noqa: E402


def test_request_basic() -> None:
    body = {
        "model": "claude-sonnet-5",
        "max_tokens": 100,
        "messages": [{"role": "user", "content": "hello"}],
    }
    out = cloudgw.anthropic_to_openai(body, "fallback")
    assert out["model"] == "claude-sonnet-5"
    assert out["max_tokens"] == 100
    assert out["messages"] == [{"role": "user", "content": "hello"}]
    assert "stream" not in out or out["stream"] is False


def test_request_system_extracted() -> None:
    body = {
        "model": "m",
        "system": [{"type": "text", "text": "You are helpful"}],
        "messages": [{"role": "user", "content": "hi"}],
    }
    out = cloudgw.anthropic_to_openai(body, "")
    assert out["messages"][0] == {"role": "system", "content": "You are helpful"}
    assert out["messages"][1]["role"] == "user"


def test_request_tools_converted() -> None:
    body = {
        "model": "m",
        "messages": [{"role": "user", "content": "x"}],
        "tools": [{
            "name": "get_weather",
            "description": "get weather",
            "input_schema": {"type": "object", "properties": {"city": {"type": "string"}}},
        }],
    }
    out = cloudgw.anthropic_to_openai(body, "")
    t = out["tools"][0]
    assert t["type"] == "function"
    assert t["function"]["name"] == "get_weather"
    assert t["function"]["parameters"]["properties"]["city"]["type"] == "string"


def test_request_tool_use_becomes_tool_calls() -> None:
    body = {
        "model": "m",
        "messages": [{
            "role": "assistant",
            "content": [
                {"type": "text", "text": "let me check"},
                {"type": "tool_use", "id": "tu_1", "name": "get_weather", "input": {"city": "BJ"}},
            ],
        }],
    }
    out = cloudgw.anthropic_to_openai(body, "")
    assistant_msgs = [m for m in out["messages"] if m.get("role") == "assistant"]
    assert any("tool_calls" in m for m in assistant_msgs)
    tc = assistant_msgs[-1]["tool_calls"][0]
    assert tc["function"]["name"] == "get_weather"
    assert json.loads(tc["function"]["arguments"]) == {"city": "BJ"}


def test_request_tool_result_becomes_role_tool() -> None:
    body = {
        "model": "m",
        "messages": [{
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "sunny"}],
        }],
    }
    out = cloudgw.anthropic_to_openai(body, "")
    tool_msgs = [m for m in out["messages"] if m.get("role") == "tool"]
    assert tool_msgs and tool_msgs[0]["tool_call_id"] == "tu_1"
    assert tool_msgs[0]["content"] == "sunny"


def test_response_text() -> None:
    data = {
        "model": "gpt-4o",
        "choices": [{"message": {"role": "assistant", "content": "hi there"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 3},
    }
    out = cloudgw.openai_to_anthropic(data, "m")
    assert out["type"] == "message"
    assert out["role"] == "assistant"
    assert out["content"][0] == {"type": "text", "text": "hi there"}
    assert out["stop_reason"] == "end_turn"
    assert out["usage"]["input_tokens"] == 11
    assert out["usage"]["output_tokens"] == 3


def test_response_tool_calls() -> None:
    data = {
        "model": "m",
        "choices": [{
            "message": {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "f", "arguments": '{"a":1}'},
                }],
            },
            "finish_reason": "tool_calls",
        }],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    }
    out = cloudgw.openai_to_anthropic(data, "m")
    assert out["content"][0]["type"] == "tool_use"
    assert out["content"][0]["name"] == "f"
    assert out["content"][0]["input"] == {"a": 1}
    assert out["stop_reason"] == "tool_use"


def test_response_bad_tool_arguments() -> None:
    data = {
        "model": "m",
        "choices": [{
            "message": {
                "role": "assistant",
                "tool_calls": [{
                    "id": "c", "type": "function",
                    "function": {"name": "f", "arguments": "not json"},
                }],
            },
            "finish_reason": "tool_calls",
        }],
    }
    out = cloudgw.openai_to_anthropic(data, "m")
    assert out["content"][0]["input"] == {"_raw": "not json"}


def test_stream_events() -> None:
    chunks = [
        b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n',
        b'data: {"choices":[{"delta":{"content":"lo"}}],"usage":{"prompt_tokens":5,"completion_tokens":2}}\n\n',
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n',
        b"data: [DONE]\n\n",
    ]
    events = list(cloudgw.convert_stream(iter(chunks), "m"))
    text = b"".join(events).decode("utf-8")
    assert "message_start" in text
    assert "content_block_delta" in text
    assert "Hel" in text and "lo" in text
    assert "message_stop" in text
    assert "end_turn" in text


def test_stream_tool_call() -> None:
    chunks = [
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1",'
        b'"function":{"name":"f","arguments":"{\\"a\\":1}"}}]}}]}\n\n',
        b'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}\n\n',
    ]
    text = b"".join(cloudgw.convert_stream(iter(chunks), "m")).decode("utf-8")
    assert "input_json_delta" in text
    assert "tool_use" in text
    assert "tool_use" in text.split("message_delta")[0]


def test_sse_format() -> None:
    raw = cloudgw.sse("message_stop", {"type": "message_stop"}).decode()
    assert raw.startswith("event: message_stop\n")
    assert raw.endswith("\n\n")
    assert "data: " in raw


def test_headers_bearer() -> None:
    h = cloudgw.upstream_headers("sk-x", "bearer")
    assert h["authorization"] == "Bearer sk-x"
    assert "x-api-key" not in h


def test_headers_x_api_key() -> None:
    h = cloudgw.upstream_headers("sk-x", "x-api-key")
    assert h["x-api-key"] == "sk-x"
    assert "authorization" not in h


def test_extra_headers_parse() -> None:
    out = cloudgw.parse_extra_headers(["X-Org: acme", "X-Trace: 123"])
    assert out == {"X-Org": "acme", "X-Trace": "123"}


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {fn.__name__}: {e}")
    print(f"\n{len(fns) - failed}/{len(fns)} 通过")
    sys.exit(1 if failed else 0)

def test_stream_single_text_start():
    """多个 text chunk 只能有一个 content_block_start（否则 Claude 显示 ?/吞字）。"""
    chunks = [
        b'data: {"choices":[{"delta":{"content":"\u4f60"}}]}\n\n',
        b'data: {"choices":[{"delta":{"content":"\u597d"}}]}\n\n',
        b'data: {"choices":[{"delta":{"content":"\u4e16\u754c"}}]}\n\n',
        b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n',
    ]
    text = b"".join(cloudgw.convert_stream(iter(chunks), "m")).decode()
    starts = text.count("event: content_block_start")
    deltas = text.count("event: content_block_delta")
    assert starts == 1, f"content_block_start 应为 1，实际 {starts}"
    assert deltas == 3, f"content_block_delta 应为 3，实际 {deltas}"
