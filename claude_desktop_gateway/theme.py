# -*- coding: utf-8 -*-
"""深色主题：Claude Desktop 风格。

只用 tkinter/ttk 标准库，不引第三方依赖（保证单文件 EXE 体积小、无安装问题）。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# ---- 配色（对齐 Claude Desktop 深色主题）----
BG        = "#1f1e1d"   # 窗口底
SURFACE   = "#262624"   # 卡片
SURFACE_2 = "#2f2f2d"   # 悬停
BORDER    = "#3a3a37"
TEXT      = "#e8e6e3"
TEXT_DIM  = "#a8a5a0"
TEXT_FAINT= "#6f6c67"
ACCENT    = "#d97757"   # Claude 橙
ACCENT_HI = "#e08a6c"
OK        = "#7fb069"
WARN      = "#d4a72c"
ERR       = "#e5534b"
SEL       = "#3a3a37"


def apply(root: tk.Tk) -> ttk.Style:
    """给整个应用套上深色主题。"""
    root.configure(bg=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=BG, foreground=TEXT,
                    fieldbackground=SURFACE, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER,
                    focuscolor=ACCENT, troughcolor=SURFACE)

    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=SURFACE)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Dim.TLabel", background=BG, foreground=TEXT_DIM)
    style.configure("Faint.TLabel", background=BG, foreground=TEXT_FAINT)
    style.configure("Card.TLabel", background=SURFACE, foreground=TEXT)
    style.configure("CardDim.TLabel", background=SURFACE, foreground=TEXT_DIM)
    style.configure("Title.TLabel", background=BG, foreground=TEXT,
                    font=("Segoe UI", 17, "bold"))
    style.configure("H1.TLabel", background=BG, foreground=TEXT,
                    font=("Segoe UI", 13, "bold"))
    style.configure("Sub.TLabel", background=BG, foreground=TEXT_DIM,
                    font=("Segoe UI", 10))

    # 输入框
    style.configure("TEntry", fieldbackground=SURFACE, foreground=TEXT,
                    insertcolor=TEXT, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER,
                    padding=8, relief="flat")
    style.map("TEntry",
              bordercolor=[("focus", ACCENT)],
              lightcolor=[("focus", ACCENT)],
              darkcolor=[("focus", ACCENT)])

    # 下拉
    style.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE,
                    foreground=TEXT, arrowcolor=TEXT_DIM,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    padding=6, relief="flat")
    style.map("TCombobox",
              fieldbackground=[("readonly", SURFACE)],
              foreground=[("readonly", TEXT)],
              arrowcolor=[("active", ACCENT)],
              bordercolor=[("focus", ACCENT)])

    # 按钮
    style.configure("TButton", background=SURFACE_2, foreground=TEXT,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    padding=(16, 9), relief="flat", font=("Segoe UI", 10))
    style.map("TButton",
              background=[("active", "#3a3a37"), ("pressed", "#2a2a28")],
              bordercolor=[("active", ACCENT)],
              foreground=[("active", TEXT)])

    style.configure("Primary.TButton", background=ACCENT, foreground="#1a1a19",
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT,
                    padding=(18, 11), relief="flat", font=("Segoe UI", 10, "bold"))
    style.map("Primary.TButton",
              background=[("active", ACCENT_HI), ("pressed", "#c2654a")],
              bordercolor=[("active", ACCENT_HI)])

    style.configure("Ghost.TButton", background=BG, foreground=TEXT_DIM,
                    bordercolor=BG, lightcolor=BG, darkcolor=BG,
                    padding=(12, 8), relief="flat", font=("Segoe UI", 10))
    style.map("Ghost.TButton",
              background=[("active", SURFACE)],
              foreground=[("active", TEXT)])

    # 复选框
    style.configure("TCheckbutton", background=SURFACE, foreground=TEXT,
                    focuscolor=ACCENT)
    style.map("TCheckbutton",
              background=[("active", SURFACE)],
              foreground=[("active", TEXT)])

    # 进度条
    style.configure("TProgressbar", background=SURFACE, troughcolor=SURFACE_2,
                    bordercolor=BORDER, lightcolor=ACCENT, darkcolor=ACCENT)

    # 滚动条
    style.configure("Vertical.TScrollbar", background=SURFACE_2,
                    troughcolor=BG, bordercolor=BG, arrowcolor=TEXT_DIM,
                    relief="flat", width=10)

    return style


def card(parent: tk.Misc, **kw) -> ttk.Frame:
    """圆角感卡片容器（用 1px 边框模拟）。"""
    return ttk.Frame(parent, style="Card.TFrame", **kw)


def sep(parent: tk.Misc) -> ttk.Frame:
    return ttk.Frame(parent, height=1, background=BORDER)


def scroll_text(parent: tk.Misc) -> tuple[tk.Text, ttk.Scrollbar]:
    """深色等宽文本框 + 滚动条。"""
    wrap = ttk.Frame(parent, style="Card.TFrame")
    wrap.pack(fill="both", expand=True)
    txt = tk.Text(wrap, bg="#191918", fg=TEXT,
                   insertbackground=TEXT, relief="flat", wrap="word",
                   font=("Cascadia Mono", 10), padx=14, pady=12,
                   spacing1=1, spacing3=2)
    sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
    txt.configure(yscrollcommand=sb.set)
    txt.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return txt, sb


def clear(txt: tk.Text) -> None:
    txt.configure(state="normal")
    txt.delete("1.0", "end")
    txt.configure(state="disabled")


def put(txt: tk.Text, text: str, tag: str | None = None) -> None:
    txt.configure(state="normal")
    if tag:
        txt.insert("end", text, tag)
    else:
        txt.insert("end", text)
    txt.configure(state="disabled")
    txt.see("end")
