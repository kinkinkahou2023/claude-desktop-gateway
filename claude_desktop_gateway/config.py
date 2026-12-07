# -*- coding: utf-8 -*-
"""配置持久化：上游地址 / API Key / 模型映射。

存在 %LOCALAPPDATA%\ClaudeDesktopGateway\profile.json
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DIR_NAME = "ClaudeDesktopGateway"
FILE_NAME = "profile.json"


def config_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / DIR_NAME


def config_path() -> Path:
    return config_dir() / FILE_NAME


def load_profile() -> dict:
    p = config_path()
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_profile(data: dict) -> None:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
