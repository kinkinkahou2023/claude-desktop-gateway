# -*- coding: utf-8 -*-
"""从 Claude 自己的模型目录读当前合法的模型 ID。

为什么必须动态读
----------------
Claude Desktop 从 https://downloads.claude.ai/model-catalog/v1/catalog.json
拉模型目录，缓存在 <userData>/model-catalog/published.json（documentBytes 是 base64）。

官方会改模型 ID。实例：``claude-haiku-4-5`` 曾经存在，现在是
``claude-haiku-4-5-20251001``；``claude-sonnet-5`` 之后又出了 ``claude-sonnet-5-5``。
写死的 ID 一旦失效，Claude 就报：

    Configured model not available
    Gateway couldn't serve claude-haiku-4-5

动态读缓存就不会有这个问题 —— 官方更新目录，Claude 刷新缓存，工具跟着变。

用途
----
1. inferenceModels 里的 name 必须是**目录里存在的 ID**，否则 Claude 直接拒绝该模型。
2. 目录里每个模型自带 effort_options（档位数量不一样），可用来给用户提示。
"""
from __future__ import annotations

import base64
import json

from . import paths

#: 读不到目录时的兜底
FALLBACK_MODELS = {
    "sonnet": "claude-sonnet-5",
    "opus": "claude-opus-5",
    "fable": "claude-fable-5",
    "haiku": "claude-haiku-4-5-20251001",
}
FALLBACK_EFFORTS = ["low", "medium", "high", "xhigh", "max"]

#: 各档位的历史候选 ID（CC Switch 硬编码的那套），目录读不到时兜底
FALLBACK_CANDIDATES = {
    "sonnet": ["claude-sonnet-5-5", "claude-sonnet-5"],
    "opus": ["claude-opus-5-5", "claude-opus-5"],
    "fable": ["claude-fable-5-2", "claude-fable-5-1", "claude-fable-5"],
    "haiku": ["claude-haiku-5-5", "claude-haiku-4-5-20251001"],
}


def _catalog() -> dict | None:
    f = paths.user_data_dir() / "model-catalog" / "published.json"
    if not f.exists():
        return None
    try:
        wrapper = json.loads(f.read_text(encoding="utf-8"))
        doc = base64.b64decode(wrapper["documentBytes"])
        return json.loads(doc)
    except Exception:
        return None


def _selector_models() -> list[dict]:
    doc = _catalog()
    if not doc:
        return []
    try:
        cfg = doc["surfaces"]["chat"]["model_selector_config"]
    except (KeyError, TypeError):
        return []
    for surface in cfg or []:
        if "models" in surface:
            return surface["models"]
    return []


def all_model_ids() -> list[str]:
    """目录里所有模型 ID。"""
    out = []
    for m in _selector_models():
        mid = m.get("id")
        if isinstance(mid, str):
            out.append(mid)
    return out


def models_by_tier() -> dict[str, list[str]]:
    """{档位: [该档位所有模型 ID]}，按目录里的推荐顺序。"""
    out: dict[str, list[str]] = {}
    for m in _selector_models():
        short = (m.get("short_name") or "").lower()
        mid = m.get("id")
        if short and isinstance(mid, str):
            out.setdefault(short, []).append(mid)
    return out


def claude_models() -> dict[str, str]:
    """{档位: 该档位主推的模型 ID}（目录里第一个）。"""
    result = dict(FALLBACK_MODELS)
    for tier, ids in models_by_tier().items():
        if tier in result and ids:
            result[tier] = ids[0]
    return result


def claude_model_for(tier: str) -> str:
    """某档位当前的模型 ID。"""
    return claude_models().get(tier, FALLBACK_MODELS.get(tier, f"claude-{tier}"))




def claude_models_for(tier: str) -> list[str]:
    """某档位的所有候选模型 ID（目录里该档位的全部模型，主推的在前）。

    为什么需要多个
    --------------
    官方会改模型 ID（claude-haiku-4-5 -> claude-haiku-4-5-20251001 ->
    claude-haiku-5-5）。CC Switch 的做法是硬编码每个档位的多个候选 ID
    （opus-5 / opus-5-5、sonnet-5 / sonnet-5-5、fable-5 / fable-5-2 / fable-5-1）。

    本工具优先用目录实时读到的（官方改名会自动跟上），
    再把历史候选作为兜底 —— 万一目录缓存过期或模型被下线，至少还有一个能用。
    """
    out: list[str] = []
    for mid in models_by_tier().get(tier, []):
        if mid not in out:
            out.append(mid)
    for mid in FALLBACK_CANDIDATES.get(tier, []):
        if mid not in out:
            out.append(mid)
    if not out:
        out = [claude_models().get(tier, f"claude-{tier}")]
    return out

def is_valid_model_id(model_id: str) -> bool:
    """模型 ID 是否在当前目录里（用于校验用户填的东西）。"""
    ids = all_model_ids()
    if not ids:
        return True  # 读不到目录就不拦
    return model_id in ids


def effort_options_for(model_id: str) -> list[str]:
    """某个模型自带的档位列表。"""
    for m in _selector_models():
        if m.get("id") == model_id:
            opts = (m.get("thinking") or {}).get("effort_options")
            if opts:
                return [o["id"] for o in opts if isinstance(o, dict) and o.get("id")]
    return list(FALLBACK_EFFORTS)


def info() -> str:
    doc = _catalog()
    if not doc:
        return "目录缓存不存在，使用内置默认值"
    return f"version {doc.get('version')}  {claude_models()}"
