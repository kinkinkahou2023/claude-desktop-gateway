"""读写 Claude Desktop 的 configLibrary 条目。

Claude Desktop 的配置优先级
---------------------------
1. <userData>/configLibrary/<appliedId>.json   <- 最高，真正生效的条目
2. <userData>/claude_desktop_config.json      <- 用户级配置，被上面覆盖

_ccswitch 之类的工具会往 configLibrary 里写一个自己的条目（名字常叫 "CC Switch"），
并把 _meta.json 的 appliedId 指过去。我们沿用同样的机制，这样：
  - 不碰用户原有配置
  - 随时可以切回（把 appliedId 指回原来的条目即可）
"""

from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import paths


@dataclass
class LibraryMeta:
    """configLibrary/_meta.json。"""

    entries: list[dict[str, Any]] = field(default_factory=list)
    applied_id: str | None = None

    @classmethod
    def load(cls) -> "LibraryMeta":
        p = paths.meta_path()
        if not p.exists():
            return cls()
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return cls()
        entries = [e for e in raw.get("entries", []) if isinstance(e, dict)]
        applied = raw.get("appliedId")
        return cls(entries=entries, applied_id=applied if isinstance(applied, str) else None)

    def save(self) -> None:
        p = paths.meta_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        out = {"entries": self.entries}
        if self.applied_id:
            out["appliedId"] = self.applied_id
        p.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    def find(self, entry_id: str) -> dict[str, Any] | None:
        for e in self.entries:
            if e.get("id") == entry_id:
                return e
        return None


@dataclass
class GatewayEntry:
    """一个 configLibrary 条目。"""

    entry_id: str
    name: str
    config: dict[str, Any]

    @classmethod
    def load(cls, entry_id: str) -> "GatewayEntry | None":
        p = paths.entry_path(entry_id)
        if not p.exists():
            return None
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        name = ""
        meta = LibraryMeta.load()
        found = meta.find(entry_id)
        if found:
            name = found.get("name", "")
        return cls(entry_id=entry_id, name=name, config=cfg if isinstance(cfg, dict) else {})

    def save(self) -> None:
        p = paths.entry_path(self.entry_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.config, indent=2, ensure_ascii=False), encoding="utf-8")

    # ---- 便捷访问 -------------------------------------------------
    @property
    def base_url(self) -> str:
        return str(self.config.get("inferenceGatewayBaseUrl", ""))

    @property
    def api_key(self) -> str:
        return str(self.config.get("inferenceGatewayApiKey", ""))

    @property
    def models(self) -> list[str]:
        v = self.config.get("inferenceModels")
        return list(v) if isinstance(v, list) else []

    def is_direct(self) -> bool:
        return self.config.get("inferenceProvider") == "gateway"


def list_entries() -> list[GatewayEntry]:
    """列出所有条目。"""
    meta = LibraryMeta.load()
    out: list[GatewayEntry] = []
    for e in meta.entries:
        eid = e.get("id")
        if not isinstance(eid, str):
            continue
        entry = GatewayEntry.load(eid)
        if entry is None:
            continue
        if not entry.name:
            entry.name = str(e.get("name", ""))
        out.append(entry)
    return out


def applied_entry() -> GatewayEntry | None:
    """当前生效的条目。"""
    meta = LibraryMeta.load()
    if not meta.applied_id:
        return None
    return GatewayEntry.load(meta.applied_id)


def create_entry(name: str, config: dict[str, Any], entry_id: str | None = None) -> GatewayEntry:
    """新建条目并切换为生效（不删除旧条目，随时可切回）。"""
    eid = entry_id or str(uuid.uuid4())
    entry = GatewayEntry(entry_id=eid, name=name, config=config)
    entry.save()

    meta = LibraryMeta.load()
    if not meta.find(eid):
        meta.entries.append({"id": eid, "name": name})
    meta.applied_id = eid
    meta.save()
    return entry


def switch_to(entry_id: str) -> GatewayEntry:
    """切换生效条目。"""
    meta = LibraryMeta.load()
    if not meta.find(entry_id):
        raise KeyError(f"没有这个条目: {entry_id}")
    meta.applied_id = entry_id
    meta.save()
    entry = GatewayEntry.load(entry_id)
    if entry is None:
        raise KeyError(f"条目文件缺失: {entry_id}")
    return entry


def backup_dir() -> Path:
    d = paths.config_library_dir() / ".backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def delete_entry(entry_id: str) -> None:
    """删除一个条目：从 _meta.json 的 entries 移除，并删掉它的 json 文件。"""
    meta = LibraryMeta.load()
    if meta.applied_id == entry_id:
        raise ValueError("不能删除正在生效的条目")
    meta.entries = [e for e in meta.entries if e.get("id") != entry_id]
    meta.save()
    p = paths.entry_path(entry_id)
    if p.exists():
        p.unlink()


def backup(tag: str = "manual") -> Path | None:
    """备份当前 _meta.json 和生效条目。"""
    d = backup_dir()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    meta = paths.meta_path()
    if not meta.exists():
        return None
    dst = d / f"meta.{stamp}.{tag}.json"
    shutil.copy2(meta, dst)

    applied = applied_entry()
    if applied:
        src = paths.entry_path(applied.entry_id)
        if src.exists():
            shutil.copy2(src, d / f"entry.{applied.entry_id}.{stamp}.{tag}.json")
    return dst
