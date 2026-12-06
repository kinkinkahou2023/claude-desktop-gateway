"""云端 LLM 接入：把 Anthropic Messages API 翻译成 OpenAI Chat Completions。

为什么需要
----------
Claude Desktop 的 gateway 模式只会说 Anthropic Messages API
（`POST /v1/messages`，SSE 流式，Anthropic 的 tool_use / thinking 块）。
绝大多数云端 LLM 服务说的是 OpenAI Chat Completions
（`POST /v1/chat/completions`，`choices[].delta.content`，`tool_calls`）。

所以中间需要一个转换层：

    Claude Desktop  ──Anthropic──>  本模块  ──OpenAI──>  云端 API
                        <──Anthropic──            <──OpenAI──

转换内容
--------
* 请求：messages -> messages（system 提取成 system 消息）、
  tools 的 input_schema -> function parameters、
  tool_use -> tool_calls、tool_result -> role=tool
* 响应：choices[].message -> Anthropic content 块
* 流式：逐 chunk 转换，保留 SSE 事件类型
* usage：映射 input_tokens/output_tokens，
  缓存字段（cache_read_input_tokens 等）按 OpenAI 侧有的填

已知限制
--------
* Anthropic 的 prompt caching（cache_control）标记无法表达给 OpenAI 侧，
  会原样丢掉 —— 意味着不会命中缓存，token 花费更高
* Anthropic 的 extended thinking 块无法完整表达，
  会降级成普通文本
* 图片内容块部分网关不支持，会降级成文字描述

用法
----
    python -m claude_desktop_gateway.cloudgw \\
        --upstream https://api.deepseek.com/v1 \\
        --api-key sk-xxx \\
        --listen 127.0.0.1:18080

然后 Claude Desktop 里填：
    cdg apply --url http://127.0.0.1:18080 --key dummy
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from typing import Any, Iterator

from . import urlrules

# ---------------------------------------------------------------- 请求转换

def anthropic_to_openai(body: dict[str, Any], default_model: str) -> dict[str, Any]:
    """Anthropic Messages 请求 -> OpenAI Chat Completions 请求。"""
    out: dict[str, Any] = {
        "model": body.get("model") or default_model,
        "messages": [],
        "stream": bool(body.get("stream")),
    }

    if body.get("max_tokens"):
        out["max_tokens"] = body["max_tokens"]
    if body.get("temperature") is not None:
        out["temperature"] = body["temperature"]
    if body.get("top_p") is not None:
        out["top_p"] = body["top_p"]
    if body.get("stop_sequences"):
        out["stop"] = body["stop_sequences"]

    # system: Anthropic 是一个顶层数组/字符串，OpenAI 是首条 system 消息
    system = body.get("system")
    sys_text = _flatten_system(system)
    if sys_text:
        out["messages"].append({"role": "system", "content": sys_text})

    for msg in body.get("messages") or []:
        role = msg.get("role", "user")
        content = msg.get("content")

        if isinstance(content, str):
            out["messages"].append({"role": role, "content": content})
            continue
        if not isinstance(content, list):
            continue

        # 内容块列表 -> 拆成若干条 OpenAI 消息
        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        tool_results: list[dict[str, Any]] = []

        for blk in content:
            if not isinstance(blk, dict):
                continue
            btype = blk.get("type")
            if btype == "text":
                text_parts.append(blk.get("text", ""))
            elif btype == "image":
                text_parts.append("[image omitted]")
            elif btype == "thinking":
                text_parts.append(blk.get("thinking", ""))
            elif btype == "tool_use":
                tool_calls.append({
                    "id": blk.get("id", f"call_{uuid.uuid4().hex[:12]}"),
                    "type": "function",
                    "function": {
                        "name": blk.get("name", "tool"),
                        "arguments": json.dumps(blk.get("input") or {}, ensure_ascii=False),
                    },
                })
            elif btype == "tool_result":
                tool_results.append({
                    "role": "tool",
                    "tool_call_id": blk.get("tool_use_id", ""),
                    "content": _flatten_tool_result(blk.get("content")),
                })

        if text_parts:
            out["messages"].append({
                "role": role,
                "content": "\n".join(p for p in text_parts if p),
            })
        for tc in tool_calls:
            out["messages"].append({"role": "assistant", "content": None, "tool_calls": [tc]})
        for tr in tool_results:
            out["messages"].append(tr)

    # tools: Anthropic input_schema -> OpenAI function parameters
    tools = body.get("tools")
    if tools:
        oai_tools = []
        for t in tools:
            if not isinstance(t, dict):
                continue
            oai_tools.append({
                "type": "function",
                "function": {
                    "name": t.get("name", "tool"),
                    "description": t.get("description", ""),
                    "parameters": t.get("input_schema") or {"type": "object", "properties": {}},
                },
            })
        if oai_tools:
            out["tools"] = oai_tools

    if body.get("tool_choice"):
        tc = body["tool_choice"]
        if isinstance(tc, dict):
            ttype = tc.get("type")
            if ttype == "any":
                out["tool_choice"] = "required"
            elif ttype == "tool" and tc.get("name"):
                out["tool_choice"] = {"type": "function",
                                      "function": {"name": tc["name"]}}
    return out


def _flatten_system(system: Any) -> str:
    if system is None:
        return ""
    if isinstance(system, str):
        return system
    if isinstance(system, list):
        parts = []
        for blk in system:
            if isinstance(blk, dict) and blk.get("type") == "text":
                parts.append(blk.get("text", ""))
            elif isinstance(blk, str):
                parts.append(blk)
        return "\n".join(parts)
    return str(system)


def _flatten_tool_result(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for blk in content:
            if isinstance(blk, dict) and blk.get("type") == "text":
                parts.append(blk.get("text", ""))
            elif isinstance(blk, str):
                parts.append(blk)
        return "\n".join(parts)
    return json.dumps(content, ensure_ascii=False)


# ---------------------------------------------------------------- 响应转换

def openai_to_anthropic(data: dict[str, Any], model: str) -> dict[str, Any]:
    """OpenAI 非流式响应 -> Anthropic Message 响应。"""
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}

    content: list[dict[str, Any]] = []
    text = msg.get("content")
    if text:
        content.append({"type": "text", "text": text})

    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        raw_args = fn.get("arguments") or "{}"
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except json.JSONDecodeError:
            args = {"_raw": raw_args}
        content.append({
            "type": "tool_use",
            "id": tc.get("id", f"toolu_{uuid.uuid4().hex[:12]}"),
            "name": fn.get("name", "tool"),
            "input": args,
        })

    if not content:
        content.append({"type": "text", "text": ""})

    usage = data.get("usage") or {}
    return {
        "id": f"msg_{uuid.uuid4().hex[:24]}",
        "type": "message",
        "role": "assistant",
        "model": data.get("model") or model,
        "content": content,
        "stop_reason": _map_stop_reason(choice.get("finish_reason")),
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        },
    }


def _map_stop_reason(finish: str | None) -> str:
    return {
        "stop": "end_turn",
        "length": "max_tokens",
        "tool_calls": "tool_use",
        "function_call": "tool_use",
        "content_filter": "stop_sequence",
    }.get(finish or "", "end_turn")


# ---------------------------------------------------------------- 流式转换
def sse(event: str, data: Any) -> bytes:
    """一条 Anthropic SSE 事件。"""
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n".encode()


def convert_stream(chunks: Iterator[bytes], model: str) -> Iterator[bytes]:
    """OpenAI SSE chunk 流 -> Anthropic SSE 事件流。"""
    msg_id = f"msg_{uuid.uuid4().hex[:24]}"
    yield sse("message_start", {
        "type": "message_start",
        "message": {
            "id": msg_id,
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 0, "output_tokens": 0},
        },
    })

    started_tools: set[str] = set()
    text_started = False
    stop_reason = "end_turn"
    input_tokens = 0
    output_tokens = 0

    for raw in chunks:
        for line in raw.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                if payload == "[DONE]":
                    break
                continue
            try:
                obj = json.loads(payload)
            except json.JSONDecodeError:
                continue

            usage = obj.get("usage")
            if isinstance(usage, dict):
                input_tokens = usage.get("prompt_tokens", input_tokens)
                output_tokens = usage.get("completion_tokens", output_tokens)

            choices = obj.get("choices") or []
            if not choices:
                continue
            choice = choices[0]
            delta = choice.get("delta") or {}

            text = delta.get("content")
            if text:
                # content_block_start 整个回复只能发一次；
                # 每个 chunk 都发会让 Claude 显示为 ? / 吞字。
                if not text_started:
                    text_started = True
                    yield sse("content_block_start", {
                        "type": "content_block_start", "index": 0,
                        "content_block": {"type": "text", "text": ""},
                    })
                yield sse("content_block_delta", {
                    "type": "content_block_delta", "index": 0,
                    "delta": {"type": "text_delta", "text": text},
                })

            for tc in delta.get("tool_calls") or []:
                idx = tc.get("index", 0)
                fn = tc.get("function") or {}
                tcid = tc.get("id") or f"toolu_{uuid.uuid4().hex[:12]}"
                if idx not in started_tools:
                    started_tools.add(idx)
                    yield sse("content_block_start", {
                        "type": "content_block_start", "index": idx + 1,
                        "content_block": {
                            "type": "tool_use", "id": tcid,
                            "name": fn.get("name", "tool"), "input": {},
                        },
                    })
                args = fn.get("arguments")
                if args:
                    yield sse("content_block_delta", {
                        "type": "content_block_delta", "index": idx + 1,
                        "delta": {"type": "input_json_delta", "partial_json": args},
                    })

            fr = choice.get("finish_reason")
            if fr:
                stop_reason = _map_stop_reason(fr)

    if text_started:
        yield sse("content_block_stop", {"type": "content_block_stop", "index": 0})
    for idx in sorted(started_tools):
        yield sse("content_block_stop", {"type": "content_block_stop", "index": idx + 1})

    yield sse("message_delta", {
        "type": "message_delta",
        "delta": {"stop_reason": stop_reason, "stop_sequence": None},
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 0,
        },
    })
    yield sse("message_stop", {"type": "message_stop"})


# ---------------------------------------------------------------- 上游调用
def upstream_headers(api_key: str, auth_scheme: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    h = {"content-type": "application/json"}
    if api_key:
        if auth_scheme == "x-api-key":
            h["x-api-key"] = api_key
        else:
            h["authorization"] = f"Bearer {api_key}"
    if extra:
        h.update(extra)
    return h


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="cdg-cloudgw",
        description="云端 LLM 接入：把 Claude Desktop 的 Anthropic 协议翻译成 OpenAI 协议",
    )
    ap.add_argument("--upstream", required=True,
                    help="上游 OpenAI 兼容地址，例如 https://api.deepseek.com/v1")
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--auth", default="bearer", choices=["bearer", "x-api-key"])
    ap.add_argument("--default-model", default="", help="Anthropic 侧没给 model 时用这个")
    ap.add_argument("--listen", default="127.0.0.1:18080", help="本地监听 host:port")
    ap.add_argument("--header", action="append", default=[],
                    help="额外请求头，格式 'Name: value'，可重复")
    ap.add_argument("--model-map", action="append", default=[],
                    help="模型名映射 'claude-sonnet-5=真实模型名'，可重复")
    return ap


def parse_extra_headers(items: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for it in items:
        if ":" in it:
            k, _, v = it.partition(":")
            out[k.strip()] = v.strip()
    return out

def parse_model_map(items) -> dict[str, str]:
    """解析 --model-map 'claude-sonnet-5=real-model'，可重复。"""
    out: dict[str, str] = {}
    for it in (items or []):
        if "=" in it:
            k, _, v = it.partition("=")
            out[k.strip()] = v.strip()
    return out
