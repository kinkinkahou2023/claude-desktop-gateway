"""复刻 Claude Desktop 对 inferenceGatewayBaseUrl 的校验规则。

来源：app.asar -> .vite/build/managedConfigSchemas.js

    var _m = new Set(["127.0.0.1","localhost","[::1]"]);

    function K(e={}){ ... bp(S().trim().url().refine((t)=>{
        try{
          let {protocol:n,hostname:r} = new URL(t);
          return n==="https:"
                   ? !e.rejectLoopback || !ym(r)
                   : n==="http:" && ( !!e.allowHttp
                                    || !!(e.allowLoopbackHttp && _m.has(r)) );
        }catch{ return false }
    }, {message: ...})) ... }

    var q = K({allowLoopbackHttp:!0});          // <- inferenceGatewayBaseUrl 用的是这个
    var km = k((e)=>{ ... }, S().min(1)...)     // 字符串形态的宽松版本

要点
----
* https  -> 任意主机都放行（rejectLoopback 未开启）
* http   -> 只有 allowHttp，或主机恰好是 127.0.0.1 / localhost / [::1]
* 其它协议（ws/wss/ftp/...）-> 一律拒绝
* 另外 URL 会被归一化：没写协议头时自动补 https://
* 允许 path（cc-switch 用的 /claude-desktop 就是 path）

因此要让 Claude Desktop 直连局域网上的明文 HTTP 服务，有两条路：
  A. 服务端提供 HTTPS            -> https://10.0.0.14:8686 直接可用
  B. 客户端本机跑 loopback 转发器 -> http://127.0.0.1:18080（hostname 命中白名单）
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

#: Claude 的 http 白名单（与 app.asar 中 _m 一致）
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})

#: 允许的协议
ALLOWED_SCHEMES = frozenset({"http", "https"})

_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)


class UrlRejected(Exception):
    """URL 不符合 Claude Desktop 的校验规则。"""

    def __init__(self, reason: str, url: str):
        super().__init__(reason)
        self.reason = reason
        self.url = url


def is_loopback_host(hostname: str) -> bool:
    """主机名是否在 Claude 的 http 白名单里（精确匹配，不是 CIDR 判断）。

    注意 IPv6：urllib 的 urlsplit("http://[::1]:80").hostname 返回 "::1"（不带方括号），
    而 app.asar 里 _m 存的是 "[::1]"（带方括号）。两边都要认。
    """
    h = (hostname or "").lower()
    if h in LOOPBACK_HOSTS:
        return True
    # urlsplit 去掉方括号的情况
    return f"[{h}]" in LOOPBACK_HOSTS


def normalize_url(url: str) -> str:
    """复刻 Claude 的预处理：去空白；没有协议头就补 https://。"""
    s = (url or "").strip()
    if s and not _SCHEME_RE.match(s):
        s = "https://" + s
    return s


def validate_gateway_url(url: str) -> str:
    """校验并返回归一化后的 URL；不合法则抛 UrlRejected。

    与 Claude 的 K({allowLoopbackHttp: true}) 行为一致。
    """
    normalized = normalize_url(url)
    if not normalized:
        raise UrlRejected("URL is empty", url)

    try:
        parts = urlsplit(normalized)
    except ValueError as e:
        raise UrlRejected(f"URL is malformed: {e}", url) from e

    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UrlRejected(
            "must be an http:// or https:// URL", normalized
        )

    if not parts.hostname:
        raise UrlRejected("URL has no host", normalized)

    if scheme == "https":
        # https 放行任意主机
        return normalized

    # http：只有 loopback 主机名放行
    if not is_loopback_host(parts.hostname):
        raise UrlRejected(
            "must use https (or http on loopback)", normalized
        )
    return normalized


def explain(url: str) -> str:
    """给人看的解释：这个 URL 能不能直接写进 Claude Desktop。"""
    normalized = normalize_url(url)
    try:
        parts = urlsplit(normalized)
    except ValueError:
        return "URL 无法解析。"

    if parts.scheme.lower() == "https":
        return f"OK — https 可直连任意主机（{parts.hostname}）"
    if parts.scheme.lower() == "http":
        host = (parts.hostname or "").lower()
        if is_loopback_host(host):
            return f"OK — http 且主机 {host} 在 Claude 的 loopback 白名单内"
        return (
            f"会被拒绝 — http 只允许 {sorted(LOOPBACK_HOSTS)}；"
            f"{host} 是局域网地址。请改用 https://，或在客户端跑 loopback 转发器。"
        )
    return f"会被拒绝 — 只支持 http/https，当前是 {parts.scheme or '(空)'}"


# ---------------------------------------------------------------- 云端
CLOUD_PROVIDERS: dict[str, dict[str, Any]] = {
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["gpt-4o", "gpt-4o-mini", "o3", "o4-mini"],
    },
    "anthropic": {
        "base_url": "https://api.anthropic.com",
        "auth": "x-api-key",
        "header": "x-api-key",
        "format": "anthropic",
        "models": ["claude-sonnet-4-5", "claude-opus-4-1", "claude-haiku-4-5"],
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    "moonshot": {
        "base_url": "https://api.moonshot.cn/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["moonshot-v1-8k", "moonshot-v1-128k"],
    },
    "qwen": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["qwen-max", "qwen-plus", "qwen-turbo"],
    },
    "siliconflow": {
        "base_url": "https://api.siliconflow.cn/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen3-235B-A22B"],
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["llama-3.3-70b-versatile"],
    },
    "together": {
        "base_url": "https://api.together.xyz/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["meta-llama/Llama-3.3-70B-Instruct-Turbo"],
    },
    "ollama": {
        "base_url": "http://127.0.0.1:11434/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["llama3.3", "qwen3"],
    },
    "lmstudio": {
        "base_url": "http://127.0.0.1:1234/v1",
        "auth": "bearer",
        "header": "Authorization",
        "format": "openai",
        "models": ["local-model"],
    },
}


def provider_base_url(provider: str) -> str | None:
    """已知厂商的默认 base URL。"""
    p = CLOUD_PROVIDERS.get(provider.lower())
    return p["base_url"] if p else None


def list_providers() -> list[tuple[str, dict[str, Any]]]:
    """所有已知厂商，按名称排序。"""
    return sorted(CLOUD_PROVIDERS.items())


def describe_provider(provider: str) -> str:
    """厂商的一行说明。"""
    p = CLOUD_PROVIDERS.get(provider.lower())
    if not p:
        return ""
    models = ", ".join(p["models"][:3])
    return f"{p['base_url']}  [{p['format']} / {p['auth']}]  例: {models}"


def detect_format(base_url: str, model: str | None = None) -> str:
    """猜上游是 Anthropic 格式还是 OpenAI 格式。"""
    u = (base_url or "").lower()
    if "/anthropic" in u or "api.anthropic.com" in u:
        return "anthropic"
    if any(k in u for k in ("/compatible-mode", "api.openai.com", "api.deepseek.com",
                            "moonshot", "dashscope", "siliconflow", "groq",
                            "together", "127.0.0.1:1234", ":11434")):
        return "openai"
    return "anthropic"

