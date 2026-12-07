"""图形界面：双击 EXE 即用，全程 0 命令。

深色主题（Claude Desktop 风格），卡片式布局。
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import font as tf, messagebox, ttk

from . import theme
from .theme import ACCENT, BG, ERR, OK, SURFACE, TEXT, TEXT_DIM, TEXT_FAINT, WARN


class App:
    """主窗口。"""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Claude Desktop Gateway")
        self.root.geometry("980x680")
        self.root.minsize(860, 600)
        theme.apply(root)

        self.q: queue.Queue = queue.Queue()
        self.f_big = tf.Font(size=17, weight="bold")
        self.f_mono = tf.Font(family="Cascadia Mono", size=10)

        self._build()
        self._poll()
        self.refresh_status()

    # ---------------------------------------------------------- 布局
    def _build(self) -> None:
        root = self.root

        # 顶部标题栏
        head = tk.Frame(root, bg=BG)
        head.pack(fill="x", padx=26, pady=(22, 4))
        tk.Label(head, text="◈  Claude Desktop Gateway", font=self.f_big,
                 fg=TEXT, bg=BG).pack(side="left")
        tk.Label(head, text="把 Claude Desktop 指向你自己的模型",
                 font=("Segoe UI", 10), fg=TEXT_FAINT, bg=BG).pack(side="left", padx=(14, 0), pady=(8, 0))

        # 主操作按钮
        actions = tk.Frame(root, bg=BG)
        actions.pack(fill="x", padx=26, pady=(14, 4))
        ttk.Button(actions, text="⚡  一键配置", style="Primary.TButton",
                   command=self.wizard).pack(side="left")
        ttk.Button(actions, text="云端接入", style="TButton",
                   command=self.cloud_wizard).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="管理条目", style="TButton",
                   command=self.manager).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="刷新", style="Ghost.TButton",
                   command=self.refresh_status).pack(side="right")

        # 状态卡片
        self.status_card = theme.card(root)
        self.status_card.pack(fill="x", padx=26, pady=(10, 8))
        self.status_lbl = tk.Label(self.status_card, text="正在读取配置...", anchor="w",
                                   bg=SURFACE, fg=TEXT_DIM,
                                   font=("Segoe UI", 10), padx=16, pady=12)
        self.status_lbl.pack(fill="x")

        # 输出区
        out = tk.Frame(root, bg=BG)
        out.pack(fill="both", expand=True, padx=26, pady=(4, 20))
        self.text, _sb = theme.scroll_text(out)
        self.text.tag_configure("ok", foreground=OK)
        self.text.tag_configure("err", foreground=ERR)
        self.text.tag_configure("warn", foreground=WARN)
        self.text.tag_configure("dim", foreground=TEXT_DIM)

    # ---------------------------------------------------------- 状态
    def refresh_status(self) -> None:
        from . import configlib

        def work():
            try:
                entries = configlib.list_entries()
                meta = configlib.LibraryMeta.load()
                cur = configlib.applied_entry()
                if not entries:
                    msg = "还没有配置条目 —— 点「一键配置」开始"
                elif cur:
                    ok = "●"
                    msg = (f"{ok} 正在使用：{cur.name}\n"
                           f"    网关地址  {cur.base_url}\n"
                           f"    模型      {len(cur.models)} 个")
                else:
                    msg = "有配置条目但没有生效的"
            except Exception as e:
                msg = f"读取失败：{e!r}"
            self.q.put(("status", msg))

        threading.Thread(target=work, daemon=True).start()

    # ---------------------------------------------------------- 动作
    def wizard(self) -> None:
        from .wizard import Wiz
        Wiz(self.root, self)

    def cloud_wizard(self) -> None:
        from .wizard import CloudWiz
        CloudWiz(self.root, self)

    def manager(self) -> None:
        from .wizard import Manager
        Manager(self.root, self)

    # ---------------------------------------------------------- 循环
    def _poll(self) -> None:
        try:
            kind, payload = self.q.get_nowait()
            if kind == "status":
                self.status_lbl.config(text=payload)
                self.status_lbl.config(fg=TEXT if payload.startswith("●") else TEXT_DIM)
            elif kind == "log":
                theme.put(self.text, payload)
            elif kind == "setup":
                theme.put(self.text, payload)
        except queue.Empty:
            pass
        self.root.after(120, self._poll)
