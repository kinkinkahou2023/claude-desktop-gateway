# -*- coding: utf-8 -*-
"""模型映射表：四行对应 Claude 的 Sonnet / Opus / Fable / Haiku。

每行：菜单显示名 | 实际请求模型（下拉） | 声明支持 1M（勾选）
不用手敲映射字符串。
"""
from __future__ import annotations

import json
import tkinter as tk
from tkinter import ttk

from . import catalog
from .theme import ACCENT, BG, SURFACE, TEXT, TEXT_DIM, TEXT_FAINT

#: (档位, 说明)  顺序同 Claude 模型选择器
ROLES = [
    ("sonnet", "日常主力"),
    ("opus", "复杂任务"),
    ("fable", "高难挑战"),
    ("haiku", "快速应答"),
]


class ModelMapTable(ttk.Frame):
    """模型映射表控件。"""

    def __init__(self, parent, models: list[str] | None = None,
                 style_prefix: str = ""):
        super().__init__(parent, style="Card.TFrame" if style_prefix == "card" else "TFrame")
        self.models = models or []
        self.rows: list[tuple[str, tk.Entry, ttk.Combobox, tk.BooleanVar]] = []
        self._build()

    def _build(self) -> None:
        hdr = ttk.Frame(self, style=self.cget("style"))
        hdr.pack(fill="x", pady=(0, 4))
        for text, w in (("模型角色", 12), ("菜单显示名", 20), ("实际请求模型", 28), ("1M", 5)):
            ttk.Label(hdr, text=text, style=self._lbl("CardDim.TLabel" if self._is_card() else "Dim.TLabel"),
                      width=w, anchor="w").pack(side="left")

        for tier, note in ROLES:
            line = ttk.Frame(self, style=self.cget("style"))
            line.pack(fill="x", pady=2)
            box = ttk.Frame(line, style=self.cget("style"))
            box.pack(side="left")
            ttk.Label(box, text=tier, style=self._lbl("Card.TLabel" if self._is_card() else "TLabel"),
                      width=12, anchor="w").pack(side="left")
            disp = ttk.Entry(box, width=20)
            disp.pack(side="left", padx=(0, 6))
            real = ttk.Combobox(box, width=28, state="normal")
            real.pack(side="left", padx=(0, 6))
            var = tk.BooleanVar(value=True)
            ttk.Checkbutton(box, variable=var).pack(side="left")
            self.rows.append((tier, disp, real, var))

    def _is_card(self) -> bool:
        return self.cget("style") == "Card.TFrame"

    def _lbl(self, s: str) -> str:
        return s

    # ---------------------------------------------------------- 数据
    def set_models(self, models: list[str]) -> None:
        """设置可选的模型列表。"""
        self.models = models
        for _t, _d, real, _v in self.rows:
            real["values"] = models
            if models and not real.get().strip():
                real.set(models[0])

    def set_rows(self, rows: list[dict]) -> None:
        """回填 [{tier, display, model, use1m}]。"""
        by_tier = {r.get("tier"): r for r in rows or []}
        for tier, disp, real, var in self.rows:
            r = by_tier.get(tier)
            if not r:
                continue
            disp.delete(0, "end")
            disp.insert(0, r.get("display", ""))
            m = r.get("model", "")
            real.delete(0, "end")
            real.insert(0, m)
            var.set(bool(r.get("use1m", True)))

    def get_rows(self) -> list[dict]:
        """取出 [{tier, display, model, use1m}]。"""
        out = []
        for tier, disp, real, var in self.rows:
            out.append({
                "tier": tier,
                "display": disp.get().strip(),
                "model": real.get().strip(),
                "use1m": bool(var.get()),
            })
        return out

    def get_mapping_str(self) -> str:
        """Claude ID -> 实际模型 的映射串（写进网关启动参数）。"""
        parts = []
        for tier, _d, real, _v in self.rows:
            cid = catalog.claude_model_for(tier)
            m = real.get().strip()
            if m:
                parts.append(f"{cid}={m}")
        return ",".join(parts)

    def get_specs(self) -> list[str]:
        """生成 configLibrary 的 inferenceModels 条目。"""
        specs = []
        for tier, disp, _real, var in self.rows:
            parts = [catalog.claude_model_for(tier)]
            if var.get():
                parts.append("1m")
            d = disp.get().strip()
            if d:
                parts.append(f"label={d}")
            specs.append(",".join(parts))
        return specs

    def defaults(self, models: list[str]) -> None:
        """用给定模型填满表格。"""
        self.set_models(models)
        for i, (tier, _d, _r, _v) in enumerate(self.rows):
            if i < len(models):
                self.rows[i][1].insert(0, models[i])
                self.rows[i][2].set(models[i])


def rows_from_mapping_str(mapping: str) -> list[dict]:
    """从 'k=v,k=v' 反推出表格行。"""
    out = []
    rev = {catalog.claude_model_for(t): t for t, _ in ROLES}
    for part in (mapping or "").split(","):
        if "=" not in part:
            continue
        k, _, v = part.partition("=")
        k = k.strip()
        tier = rev.get(k)
        if tier is None:
            for t, _ in ROLES:
                if k.startswith(f"claude-{t}"):
                    tier = t
                    break
        if tier:
            out.append({"tier": tier, "display": v.strip(), "model": v.strip(), "use1m": True})
    return out
