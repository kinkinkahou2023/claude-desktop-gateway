"""云端接入向导：深色主题，0 命令。

厂商 -> Key -> 获取模型列表 -> 四个档位分别映射到哪个模型 -> 保存。
"""
from __future__ import annotations

import json
import threading
import tkinter as tk
from tkinter import font as tf, messagebox, ttk
from urllib.parse import urlsplit

from . import catalog, theme, urlrules
from .theme import ACCENT, BG, ERR, OK, SURFACE, TEXT, TEXT_DIM, TEXT_FAINT, WARN

#: 四个模型角色（对应 Claude 的 sonnet/opus/fable/haiku）
ROLES = [
    ("Sonnet", "sonnet", "日常主力"),
    ("Opus",   "opus",   "复杂任务"),
    ("Fable",  "fable",  "高难挑战"),
    ("Haiku",  "haiku",  "快速应答"),
]


class CloudWiz:
    """云端接入向导窗口。"""

    def __init__(self, parent, app):
        self.app = app
        self.win = tk.Toplevel(parent)
        self.win.title("云端接入")
        self.win.geometry("940x660")
        self.win.minsize(880, 600)
        self.win.configure(bg=BG)
        self.model_ids: list[str] = []
        self.rows = []
        self._build()

    def _build(self) -> None:
        win = self.win

        # 标题
        tk.Label(win, text="◈  云端接入", font=tf.Font(size=16, weight="bold"),
                 fg=TEXT, bg=BG).pack(anchor="w", padx=26, pady=(20, 2))
        tk.Label(win, text="Claude 只说 Anthropic 协议，这里把请求转给任意云端模型",
                 font=("Segoe UI", 10), fg=TEXT_FAINT, bg=BG).pack(anchor="w", padx=26)

        # 表单卡片
        form = theme.card(win)
        form.pack(fill="x", padx=26, pady=(16, 10))

        r1 = ttk.Frame(form, style="Card.TFrame")
        r1.pack(fill="x", padx=16, pady=(14, 6))
        ttk.Label(r1, text="厂商", style="Card.TLabel").pack(side="left")
        self.provider = ttk.Combobox(r1, width=18, state="readonly",
                                     values=[n for n, _ in urlrules.list_providers()])
        self.provider.set("deepseek")
        self.provider.pack(side="left", padx=(8, 16))
        self.provider.bind("<<ComboboxSelected>>", lambda e: self._on_provider())
        ttk.Label(r1, text="API Key", style="Card.TLabel").pack(side="left")
        self.key = ttk.Entry(r1, width=34)
        self.key.pack(side="left", padx=(8, 0))

        r2 = ttk.Frame(form, style="Card.TFrame")
        r2.pack(fill="x", padx=16, pady=(6, 14))
        ttk.Label(r2, text="上游地址", style="Card.TLabel").pack(side="left")
        self.base = ttk.Entry(r2, width=52)
        self.base.pack(side="left", padx=(8, 12))
        self.btn_fetch = ttk.Button(r2, text="⇩ 获取模型列表", style="TButton",
                                    command=self.fetch)
        self.btn_fetch.pack(side="left")
        self.hint = ttk.Label(r2, text="点一下自动列出云端支持的模型", style="CardDim.TLabel")
        self.hint.pack(side="left", padx=(10, 0))

        self._on_provider()

        # 档位映射表
        tbl_card = theme.card(win)
        tbl_card.pack(fill="both", expand=True, padx=26, pady=(0, 10))
        hdr = ttk.Frame(tbl_card, style="Card.TFrame")
        hdr.pack(fill="x", padx=16, pady=(14, 4))
        for text, w in (("模型角色", 14), ("菜单显示名", 22), ("实际请求模型", 30), ("1M", 6)):
            ttk.Label(hdr, text=text, style="Card.TLabel",
                      width=w, anchor="w").pack(side="left")

        self.rows = []
        for i, (label, tier, note) in enumerate(ROLES):
            line = ttk.Frame(tbl_card, style="Card.TFrame")
            line.pack(fill="x", padx=16, pady=3)
            ttk.Label(line, text=label, style="Card.TLabel", width=14,
                      anchor="w").pack(side="left")
            disp = ttk.Entry(line, width=22)
            disp.insert(0, label)
            disp.pack(side="left", padx=(0, 8))
            real = ttk.Combobox(line, width=30, state="normal")
            real.pack(side="left", padx=(0, 8))
            var = tk.BooleanVar(value=True)
            ttk.Checkbutton(line, variable=var, style="TCheckbutton").pack(side="left")
            self.rows.append((tier, disp, real, var))
        tk.Label(tbl_card, text="在 Claude 里切换模型 = 切换这里对应的云端模型和价格档",
                 style="CardDim.TLabel", font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(6, 14))

        # 底部
        bot = ttk.Frame(win)
        bot.pack(fill="x", padx=26, pady=(0, 20))
        ttk.Button(bot, text="保存并应用", style="Primary.TButton",
                   command=self.save).pack(side="right")
        ttk.Button(bot, text="取消", style="Ghost.TButton",
                   command=self.win.destroy).pack(side="right", padx=8)

    def _on_provider(self) -> None:
        p = urlrules.CLOUD_PROVIDERS.get(self.provider.get().strip(), {})
        self.base.delete(0, "end")
        self.base.insert(0, p.get("base_url", ""))
        auth = p.get("auth", "bearer")
        self.key.insert(0, "")

    # ---------------------------------------------------------- 取模型
    def fetch(self) -> None:
        base = self.base.get().strip().rstrip("/")
        key = self.key.get().strip()
        self.btn_fetch.config(state="disabled", text="获取中...")
        self.hint.config(text="正在拉取模型列表...")

        def work():
            ids, err = self._pull(base, key)
            self.win.after(0, lambda: self._fetched(ids, err))

        threading.Thread(target=work, daemon=True).start()

    def _pull(self, base: str, key: str) -> tuple[list[str], str]:
        import urllib.request
        u = base + "/models"
        req = urllib.request.Request(u, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key or 'x'}",
            "x-api-key": key or "x",
        })
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            return [], str(e)
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return [], "响应里没有 data 数组"
        return [str(it.get("id")) for it in items if isinstance(it, dict) and it.get("id")], ""

    def _fetched(self, ids: list[str], err: str) -> None:
        self.btn_fetch.config(state="normal", text="⇩ 获取模型列表")
        if err:
            self.hint.config(text=f"失败：{err[:40]}")
            messagebox.showerror("获取失败", err, parent=self.win)
            return
        self.model_ids = ids
        for tier, disp, real, var in self.rows:
            real["values"] = ids
            if ids:
                real.set(ids[0])
                disp.delete(0, "end")
                disp.insert(0, ids[0])
        self.hint.config(text=f"✓ 找到 {len(ids)} 个模型")

    # ---------------------------------------------------------- 保存
    def save(self) -> None:
        base = self.base.get().strip().rstrip("/")
        key = self.key.get().strip()
        provider = self.provider.get().strip()
        if not base:
            messagebox.showerror("缺少上游地址", "请填上游地址", parent=self.win)
            return
        if not key:
            messagebox.showerror("缺少 API Key", "请填 API Key", parent=self.win)
            return

        specs, reals, labels = [], [], []
        for tier, disp, real, var in self.rows:
            label = disp.get().strip()
            real_model = real.get().strip()
            cid = catalog.claude_model_for(tier)
            parts = [cid]
            if var.get():
                parts.append("1m")
            if label:
                parts.append(f"label={label}")
            specs.append(",".join(parts))
            reals.append(real_model)
            labels.append(f"{tier}→{real_model}")

        self.win.destroy()
        self.app.status.config(text="正在配置云端 ...")
        self.app.root.update()
        self.app.run_cloud(base, key, provider, specs, reals, labels)

class Manager:
    """条目管理：启用 / 删除 / 新建，全程点按钮。"""

    def __init__(self, parent, app):
        self.app = app
        self.win = tk.Toplevel(parent)
        self.win.title("管理配置条目")
        self.win.geometry("880x520")
        self.win.minsize(760, 420)
        self.win.configure(bg=BG)
        self._build()
        self.refresh()

    def _build(self) -> None:
        win = self.win
        tk.Label(win, text="◈  配置条目", font=tf.Font(size=15, weight="bold"),
                 fg=TEXT, bg=BG).pack(anchor="w", padx=26, pady=(20, 2))
        tk.Label(win, text="点击「启用」切换当前生效的网关",
                 font=("Segoe UI", 10), fg=TEXT_FAINT, bg=BG).pack(anchor="w", padx=26)

        self.list = theme.card(win)
        self.list.pack(fill="both", expand=True, padx=26, pady=(14, 10))

        bot = ttk.Frame(win)
        bot.pack(fill="x", padx=26, pady=(0, 20))
        ttk.Button(bot, text="刷新", style="TButton",
                   command=self.refresh).pack(side="left")
        ttk.Button(bot, text="关闭", style="Ghost.TButton",
                   command=self.win.destroy).pack(side="right")

    def refresh(self) -> None:
        from . import configlib
        for w in list(self.list.winfo_children()):
            w.destroy()
        meta = configlib.LibraryMeta.load()
        entries = configlib.list_entries()
        if not entries:
            ttk.Label(self.list, text="还没有配置条目", style="CardDim.TLabel").pack(
                anchor="w", padx=16, pady=14)
            return
        for e in entries:
            active = e.entry_id == meta.applied_id
            row = ttk.Frame(self.list, style="Card.TFrame")
            row.pack(fill="x", padx=16, pady=6)
            mark = tk.Label(row, text="●" if active else "○",
                            fg=OK if active else TEXT_FAINT,
                            bg=SURFACE, font=("Segoe UI", 11))
            mark.pack(side="left")
            ttk.Label(row, text=e.name or "(无名)", style="Card.TLabel",
                      width=26, anchor="w").pack(side="left")
            ttk.Label(row, text=e.base_url or "", style="CardDim.TLabel",
                      width=40, anchor="w").pack(side="left")
            ttk.Label(row, text=f"{len(e.models)} 模型", style="CardDim.TLabel").pack(side="left")
            if not active:
                ttk.Button(row, text="启用", style="TButton",
                           command=lambda i=e.entry_id: self.activate(i)).pack(side="right", padx=4)
                ttk.Button(row, text="删除", style="Ghost.TButton",
                           command=lambda i=e.entry_id: self.remove(i)).pack(side="right")
            else:
                ttk.Label(row, text="  生效中", style="CardDim.TLabel").pack(side="right")

    def activate(self, entry_id: str) -> None:
        from . import configlib
        configlib.switch_to(entry_id)
        self.refresh()
        self.app.refresh_status()

    def remove(self, entry_id: str) -> None:
        from . import configlib
        e = configlib.GatewayEntry.load(entry_id)
        if not e:
            return
        if not messagebox.askyesno("删除确认",
                                   f"确定删除「{e.name}」？",
                                   parent=self.win):
            return
        try:
            configlib.delete_entry(entry_id)
            self.refresh()
            self.app.refresh_status()
        except Exception as ex:
            messagebox.showerror("删除失败", str(ex), parent=self.win)
