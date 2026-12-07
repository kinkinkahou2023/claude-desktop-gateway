# -*- coding: utf-8 -*-
"""后端预设：把「用什么模型服务」变成一次点击。

不同后端的差别有两点，界面上必须让用户选：
1. 地址和端口
2. 协议格式
   - Anthropic Messages 原生：Strata / PolyStrata（自带 /v1/messages）
   - OpenAI Chat Completions：llama.cpp / Ollama / vLLM 等（只有 /v1/chat/completions，
     需要网关做协议转换）
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Backend:
    """一个后端预设。"""

    key: str
    label: str
    default_host: str          # 例如 10.0.0.14
    default_port: int
    path: str                 # 追加在 host:port 之后
    fmt: str                  # "anthropic" | "openai"
    key_hint: str = ""         # API Key 提示
    note: str = ""


BACKENDS = [
    Backend(
        key="strata", label="Strata（Qwen4 等，局域网）",
        default_host="10.0.0.14", default_port=8686, path="/v1",
        fmt="anthropic", key_hint="strata-local",
        note="Strata 自带 Anthropic Messages API；局域网 http 需服务端 TLS 终结",
    ),
    Backend(
        key="strata-local", label="Strata（本机 127.0.0.1）",
        default_host="127.0.0.1", default_port=8686, path="/v1",
        fmt="anthropic", key_hint="strata-local",
        note="本机 loopback，http 可直连，无需 TLS",
    ),
    Backend(
        key="polystrata", label="PolyStrata（Qwen3.6 等，局域网）",
        default_host="10.0.0.14", default_port=8686, path="/v1",
        fmt="anthropic", key_hint="strata-local",
        note="PolyStrata 自带 Anthropic Messages API；局域网 http 需服务端 TLS 终结",
    ),
    Backend(
        key="polystrata-local", label="PolyStrata（本机 127.0.0.1）",
        default_host="127.0.0.1", default_port=8686, path="/v1",
        fmt="anthropic", key_hint="strata-local",
        note="本机 loopback，http 可直连，无需 TLS",
    ),
    Backend(
        key="llamacpp-local", label="llama.cpp / vLLM（本机 127.0.0.1）",
        default_host="127.0.0.1", default_port=8080, path="/v1",
        fmt="openai", key_hint="通常不需要 key",
        note="本机 loopback：http 可直连，只需协议转换",
    ),
    Backend(
        key="llamacpp", label="llama.cpp / vLLM（局域网）",
        default_host="10.0.0.14", default_port=8080, path="/v1",
        fmt="openai", key_hint="通常不需要 key",
        note="局域网：http 会被 Claude 拒，需服务端 TLS 终结或客户端转发器",
    ),
    Backend(
        key="ollama-local", label="Ollama（本机 127.0.0.1）",
        default_host="127.0.0.1", default_port=11434, path="/v1",
        fmt="openai", key_hint="通常不需要 key",
        note="本机 loopback：http 可直连，只需协议转换",
    ),
    Backend(
        key="ollama", label="Ollama（局域网）",
        default_host="10.0.0.14", default_port=11434, path="/v1",
        fmt="openai", key_hint="通常不需要 key",
        note="局域网：http 会被 Claude 拒，需服务端 TLS 终结或客户端转发器",
    ),
    Backend(
        key="custom", label="自定义（手填地址）",
        default_host="", default_port=0, path="",
        fmt="anthropic", key_hint="",
        note="自己填完整地址和格式",
    ),
]

BY_KEY = {b.key: b for b in BACKENDS}

#: 上游格式（对应 cc-switch 的「上游格式」）
FORMATS = [
    ("anthropic", "Anthropic Messages（原生）"),
    ("openai", "OpenAI Chat Completions（需转换）"),
]


def by_key(key: str) -> Backend:
    return BY_KEY.get(key, BY_KEY["custom"])


def fmt_label(fmt: str) -> str:
    for k, label in FORMATS:
        if k == fmt:
            return label
    return FORMATS[0][1]


def is_anthropic(fmt: str) -> bool:
    return fmt != "openai"


def can_direct(url: str, fmt: str = "anthropic") -> tuple[bool, str]:
    """Claude Desktop 能否**零损耗**直连这个 URL（完全不经本地网关）。

    两个条件必须同时满足：
    1. 地址规则：https 任意主机；http 仅 loopback
    2. 协议：上游必须是 Anthropic Messages 格式。
       Claude 只发 Anthropic 协议；OpenAI 格式（llama.cpp/Ollama/vLLM）
       必须经过本地网关做协议转换，否则 Claude 的请求根本看不懂。
    """
    from . import urlrules
    try:
        u = urlrules.normalize_url(url)
        parts = u.split("/", 3)
        scheme = parts[0].lower()
        hostport = parts[2] if len(parts) > 2 else ""
        host = hostport.split(":")[0].lower()
    except Exception:
        return False, "地址无法解析"
    if fmt == "openai":
        return False, ("上游是 OpenAI 格式，Claude 只会发 Anthropic 协议。"
                       "必须走本地网关做协议转换（选「本地网关」模式）")
    if scheme == "https":
        return True, "https + Anthropic 格式，可零损耗直连"
    if urlrules.is_loopback_host(host):
        return True, "http + loopback + Anthropic 格式，可零损耗直连"
    return False, ("http 只能直连 loopback（127.0.0.1 / localhost / [::1]）。"
                   "局域网地址需要：① 服务端加 TLS 终结（https）② 或客户端跑转发器")
