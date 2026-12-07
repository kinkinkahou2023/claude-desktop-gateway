# -*- coding: utf-8 -*-
"""图形向导：填地址 -> 获取模型列表 -> 模型映射表 -> 保存。小白不用记任何格式。"""
import json
import threading
import tkinter as tk
from tkinter import font as tf, messagebox, ttk
from urllib.parse import urlsplit

from . import catalog, urlrules

ROLES = ["sonnet", "opus", "fable", "haiku"]
# Claude 认识的模型 ID 必须带版本号，否则报 "Configured model not available"
# Claude 模型 ID 从模型目录动态读（catalog.py），官方改名不会失效
COLORS = {"bg": "#1e1e1e", "panel": "#252526", "fg": "#d4d4d4",
          "accent": "#4ec9b0", "blue": "#569cd6", "purple": "#c586c0"}


class Wiz:
    def __init__(self, parent, app):
        self.app = app
        self.win = tk.Toplevel(parent)
        self.win.title("一键配置向导")
        self.win.geometry("940x560")
        self.win.minsize(860, 520)
        self.win.configure(bg=COLORS["bg"])
        self.model_ids = []
        self._build()

    def _build(self):
        top = tk.Frame(self.win, bg=COLORS["bg"])
        top.pack(fill="x", padx=18, pady=(16, 6))
        tk.Label(top, text="◈ 一键配置", font=tf.Font(size=16, weight="bold"),
                 fg=COLORS["accent"], bg=COLORS["bg"]).pack(side="left")

        f = tf.Font(size=10)
        fb = tf.Font(size=10, weight="bold")

        row1 = tk.Frame(self.win, bg=COLORS["bg"])
        row1.pack(fill="x", padx=18, pady=6)
        tk.Label(row1, text="LLM 地址：", fg=COLORS["fg"], bg=COLORS["bg"], font=fb).pack(side="left")
        self.addr = tk.Entry(row1, bg="#161616", fg=COLORS["fg"], font=f, width=48,
                             insertbackground=COLORS["fg"], relief="flat")
        self.addr.insert(0, "http://10.0.0.14:8686")
        self.addr.pack(side="left", padx=6, ipady=4)
        tk.Label(row1, text="API Key：", fg=COLORS["fg"], bg=COLORS["bg"], font=fb).pack(side="left", padx=(16, 0))
        self.key = tk.Entry(row1, bg="#161616", fg=COLORS["fg"], font=f, width=18,
                            insertbackground=COLORS["fg"], relief="flat", show="")
        self.key.insert(0, "strata-local")
        self.key.pack(side="left", padx=6, ipady=4)

        row2 = tk.Frame(self.win, bg=COLORS["bg"])
        row2.pack(fill="x", padx=18, pady=4)
        self.btn_fetch = tk.Button(row2, text="⇩ 获取模型列表", command=self.fetch,
                                   bg=COLORS["blue"], fg="#fff", font=fb,
                                   relief="flat", padx=14, pady=6)
        self.btn_fetch.pack(side="left")
        self.fetch_hint = tk.Label(row2, text="点一下自动列出你 LLM 支持的模型", fg="#888", bg=COLORS["bg"])
        self.fetch_hint.pack(side="left", padx=12)

        tbl = tk.Frame(self.win, bg=COLORS["panel"], padx=10, pady=10)
        tbl.pack(fill="both", expand=True, padx=18, pady=10)
        heads = ["模型角色", "菜单显示名（随便写）", "实际请求模型（选一个）", "声明 1M"]
        widths = [12, 26, 30, 10]
        for i, h in enumerate(heads):
            tk.Label(tbl, text=h, fg=COLORS["accent"], bg=COLORS["panel"],
                     font=fb, anchor="w").grid(row=0, column=i, padx=6, pady=(0, 8), sticky="w")

        self.rows = []
        for ri, role in enumerate(ROLES, start=1):
            tk.Label(tbl, text=role, fg=COLORS["purple"], bg=COLORS["panel"],
                     font=fb, width=widths[0], anchor="w").grid(row=ri, column=0, padx=6, pady=4, sticky="w")
            disp = tk.Entry(tbl, bg="#161616", fg=COLORS["fg"], font=f, width=widths[1],
                            insertbackground=COLORS["fg"], relief="flat")
            disp.insert(0, f"我的 {role}")
            disp.grid(row=ri, column=1, padx=6, pady=4, ipady=3, sticky="w")

            real = ttk.Combobox(tbl, width=widths[2], font=f, state="normal")
            real.set("")
            real.grid(row=ri, column=2, padx=6, pady=4, sticky="w")

            v = tk.BooleanVar(value=True)
            tk.Checkbutton(tbl, variable=v, bg=COLORS["panel"], fg=COLORS["fg"],
                           selectcolor="#2d2d30", activebackground=COLORS["panel"]).grid(
                           row=ri, column=3, padx=6, pady=4, sticky="w")
            self.rows.append((role, disp, real, v))

        tip = tk.Label(self.win, text='获取模型列表后，「实际请求模型」那列会自动填好；留空则自动用 Sonnet。',
                       fg="#888", bg=COLORS["bg"], font=tf.Font(size=9))
        tip.pack(padx=18, pady=(0, 4), anchor="w")

        bot = tk.Frame(self.win, bg=COLORS["bg"])
        bot.pack(fill="x", padx=18, pady=12)
        tk.Button(bot, text="保存并应用", command=self.save, bg="#ce9178", fg="#1a1a1a",
                  font=fb, relief="flat", padx=18, pady=8).pack(side="right")
        tk.Button(bot, text="取消", command=self.win.destroy, bg=COLORS["panel"],
                  fg=COLORS["fg"], font=fb, relief="flat", padx=14, pady=8).pack(side="right", padx=8)

    def _base(self):
        u = self.addr.get().strip().rstrip("/")
        for s in ("/v1", "/v1/"):
            if u.endswith(s):
                u = u[:-len(s)]
        return u

    def fetch(self):
        url = self._base()
        key = self.key.get().strip()
        self.btn_fetch.config(state="disabled", text="获取中...")
        self.fetch_hint.config(text="正在拉取模型列表...")

        def work():
            from . import setup
            # 远端可达才能拉；若是局域网地址，直接用远端拉
            ids, err = self._fetch_models(url, key)
            self.win.after(0, lambda: self._fetch_done(ids, err))

        threading.Thread(target=work, daemon=True).start()

    def _fetch_models(self, base, key):
        import urllib.request
        u = base + "/v1/models"
        req = urllib.request.Request(u, headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + (key or "x"),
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
        ids = [str(it.get("id")) for it in items if isinstance(it, dict) and it.get("id")]
        return ids, ""

    def _fetch_done(self, ids, err):
        self.btn_fetch.config(state="normal", text="⇩ 获取模型列表")
        if err:
            self.fetch_hint.config(text="失败: " + err[:60])
            messagebox.showerror("获取失败", err, parent=self.win)
            return
        self.model_ids = ids
        for role, disp, real, v in self.rows:
            real["values"] = ids
            if ids:
                real.set(ids[0])
        self.fetch_hint.config(text=f"✓ 找到 {len(ids)} 个模型，已自动填入")

    def save(self):
        url = self._base()
        key = self.key.get().strip()
        name = "我的模型"
        specs = []
        for role, disp, real, v in self.rows:
            real_model = (real.get() or "").strip() or f"claude-{role}"
            display = (disp.get() or "").strip()
            # 模型 ID 必须用官方目录里真实存在的，否则 Claude 报
            # "Configured model not available"。目录会随官方更新自动刷新。
            # 原生 Claude 模型 ID —— Claude 必须认得它，Effort 档位才会自动出现。
            # 优先用目录实时的（官方改名自动跟上），再退回历史候选。
            parts = [catalog.claude_model_for(role)]
            if v.get():
                parts.append("1m")
            if display:
                parts.append(f"label={display}")
            specs.append(",".join(parts))

        self.win.destroy()
        self.app.status.config(text="正在配置 ...")
        self.app.root.update()
        # 复用 app 的 run_setup：传多条 spec
        self.app.run_models(url, key, name, specs, self.model_ids)

class CloudWiz:
    """云端接入向导：厂商下拉 -> Key -> 获取模型 -> 映射表 -> 保存。"""
    def __init__(self, parent, app):
        self.app = app
        self.win = tk.Toplevel(parent)
        self.win.title("云端接入向导")
        self.win.geometry("940x560")
        self.win.minsize(860, 520)
        self.win.configure(bg=COLORS["bg"])
        self.model_ids = []
        self._build()

    def _build(self):
        from . import urlrules
        top = tk.Frame(self.win, bg=COLORS["bg"])
        top.pack(fill="x", padx=18, pady=(16, 6))
        tk.Label(top, text="◈ 云端接入", font=tf.Font(size=16, weight="bold"),
                 fg=COLORS["accent"], bg=COLORS["bg"]).pack(side="left")

        f = tf.Font(size=10)
        fb = tf.Font(size=10, weight="bold")
        row1 = tk.Frame(self.win, bg=COLORS["bg"])
        row1.pack(fill="x", padx=18, pady=6)
        tk.Label(row1, text="厂商：", fg=COLORS["fg"], bg=COLORS["bg"], font=fb).pack(side="left")
        names = [n for n, _ in urlrules.list_providers()]
        self.provider = ttk.Combobox(row1, values=names, width=18, font=f, state="readonly")
        self.provider.set("deepseek")
        self.provider.pack(side="left", padx=6)
        self.provider.bind("<<ComboboxSelected>>", self._on_provider)

        tk.Label(row1, text="API Key：", fg=COLORS["fg"], bg=COLORS["bg"], font=fb).pack(side="left", padx=(16, 0))
        self.key = tk.Entry(row1, bg="#161616", fg=COLORS["fg"], font=f, width=32,
                            insertbackground=COLORS["fg"], relief="flat")
        self.key.pack(side="left", padx=6, ipady=4)

        row2 = tk.Frame(self.win, bg=COLORS["bg"])
        row2.pack(fill="x", padx=18, pady=4)
        tk.Label(row2, text="上游地址：", fg=COLORS["fg"], bg=COLORS["bg"], font=fb).pack(side="left")
        self.base = tk.Entry(row2, bg="#161616", fg=COLORS["fg"], font=f, width=48,
                             insertbackground=COLORS["fg"], relief="flat")
        self.base.pack(side="left", padx=6, ipady=4)
        self._set_base("deepseek")

        row3 = tk.Frame(self.win, bg=COLORS["bg"])
        row3.pack(fill="x", padx=18, pady=4)
        self.btn_fetch = tk.Button(row3, text="⇩ 获取模型列表", command=self.fetch,
                                   bg=COLORS["blue"], fg="#fff", font=fb, relief="flat", padx=14, pady=6)
        self.btn_fetch.pack(side="left")
        self.hint = tk.Label(row3, text="点一下自动列出云端模型", fg="#888", bg=COLORS["bg"])
        self.hint.pack(side="left", padx=12)

        tbl = tk.Frame(self.win, bg=COLORS["panel"], padx=10, pady=10)
        tbl.pack(fill="both", expand=True, padx=18, pady=10)
        heads = ["模型角色", "菜单显示名", "实际请求模型（选一个）", "声明 1M"]
        for i, h in enumerate(heads):
            tk.Label(tbl, text=h, fg=COLORS["accent"], bg=COLORS["panel"], font=fb,
                     anchor="w").grid(row=0, column=i, padx=6, pady=(0, 8), sticky="w")
        self.rows = []
        for ri, role in enumerate(ROLES, start=1):
            tk.Label(tbl, text=role, fg=COLORS["purple"], bg=COLORS["panel"], font=fb,
                     width=12, anchor="w").grid(row=ri, column=0, padx=6, pady=4, sticky="w")
            disp = tk.Entry(tbl, bg="#161616", fg=COLORS["fg"], font=f, width=26,
                            insertbackground=COLORS["fg"], relief="flat")
            disp.insert(0, f"云端 {role}")
            disp.grid(row=ri, column=1, padx=6, pady=4, ipady=3, sticky="w")
            real = ttk.Combobox(tbl, width=30, font=f, state="normal")
            real.grid(row=ri, column=2, padx=6, pady=4, sticky="w")
            v = tk.BooleanVar(value=True)
            tk.Checkbutton(tbl, variable=v, bg=COLORS["panel"], fg=COLORS["fg"],
                           selectcolor="#2d2d30", activebackground=COLORS["panel"]).grid(
                           row=ri, column=3, padx=6, pady=4, sticky="w")
            self.rows.append((role, disp, real, v))

        bot = tk.Frame(self.win, bg=COLORS["bg"])
        bot.pack(fill="x", padx=18, pady=12)
        tk.Button(bot, text="保存并应用", command=self.save, bg="#ce9178", fg="#1a1a1a",
                  font=fb, relief="flat", padx=18, pady=8).pack(side="right")
        tk.Button(bot, text="取消", command=self.win.destroy, bg=COLORS["panel"],
                  fg=COLORS["fg"], font=fb, relief="flat", padx=14, pady=8).pack(side="right", padx=8)

    def _set_base(self, name):
        from . import urlrules
        u = urlrules.provider_base_url(name) or ""
        self.base.delete(0, "end")
        self.base.insert(0, u)

    def _on_provider(self, event=None):
        self._set_base(self.provider.get().strip())

    def fetch(self):
        base = self.base.get().strip().rstrip("/")
        key = self.key.get().strip()
        self.btn_fetch.config(state="disabled", text="获取中...")

        def work():
            ids, err = self._fetch(base, key)
            self.win.after(0, lambda: self._done(ids, err))
        threading.Thread(target=work, daemon=True).start()

    def _fetch(self, base, key):
        import urllib.request
        u = base + "/models"
        req = urllib.request.Request(u, headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + (key or "x")})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            return [], str(e)
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return [], "响应里没有 data 数组"
        ids = [str(it.get("id")) for it in items if isinstance(it, dict) and it.get("id")]
        return ids, ""

    def _done(self, ids, err):
        self.btn_fetch.config(state="normal", text="⇩ 获取模型列表")
        if err:
            self.hint.config(text="失败: " + err[:60])
            messagebox.showerror("获取失败", err, parent=self.win)
            return
        self.model_ids = ids
        for role, disp, real, v in self.rows:
            real["values"] = ids
            if ids:
                real.set(ids[0])
        self.hint.config(text=f"✓ 找到 {len(ids)} 个模型，已自动填入")

    def save(self):
        base = self.base.get().strip().rstrip("/")
        key = self.key.get().strip()
        provider = self.provider.get().strip()
        specs = []
        reals = []
        for role, disp, real, v in self.rows:
            display = (disp.get() or "").strip()
            real_model = (real.get() or "").strip()
            # 模型 ID 必须用官方目录里真实存在的，否则 Claude 报
            # "Configured model not available"。目录会随官方更新自动刷新。
            parts = [catalog.claude_model_for(role)]
            if v.get():
                parts.append("1m")
            if display:
                parts.append(f"label={display}")
            specs.append(",".join(parts))
            reals.append(real_model)
        self.win.destroy()
        self.app.status.config(text="正在配置云端 ...")
        self.app.root.update()
        self.app.run_cloud(base, key, provider, specs, reals)
class Manager:
    """条目管理：列表 + 启用 + 删除，不用看命令行。"""
    def __init__(self, parent, app):
        self.app = app
        self.win = tk.Toplevel(parent)
        self.win.title("管理配置条目")
        self.win.geometry("760x460")
        self.win.configure(bg=COLORS["bg"])
        self._build()
        self.refresh()

    def _build(self):
        top = tk.Frame(self.win, bg=COLORS["bg"])
        top.pack(fill="x", padx=18, pady=(14, 8))
        tk.Label(top, text="◈ 配置条目", font=tf.Font(size=15, weight="bold"),
                 fg=COLORS["accent"], bg=COLORS["bg"]).pack(side="left")
        tk.Button(top, text="刷新", command=self.refresh, bg=COLORS["panel"],
                  fg=COLORS["fg"], font=tf.Font(size=10), relief="flat",
                  padx=10, pady=4).pack(side="right")

        self.listbox = tk.Frame(self.win, bg=COLORS["panel"])
        self.listbox.pack(fill="both", expand=True, padx=18, pady=8)

    def refresh(self):
        from . import configlib
        for w in list(self.listbox.winfo_children()):
            w.destroy()
        meta = configlib.LibraryMeta.load()
        entries = configlib.list_entries()
        f = tf.Font(size=10)
        fb = tf.Font(size=10, weight="bold")
        for i, e in enumerate(entries):
            row = tk.Frame(self.listbox, bg=COLORS["panel"], padx=10, pady=6)
            row.pack(fill="x", pady=3)
            active = e.entry_id == meta.applied_id
            mark = "● 生效中" if active else "○"
            tk.Label(row, text=mark, fg=COLORS["accent"] if active else "#666",
                     bg=COLORS["panel"], font=fb, width=9, anchor="w").pack(side="left")
            tk.Label(row, text=e.name or "?", fg=COLORS["fg"], bg=COLORS["panel"],
                     font=fb, width=22, anchor="w").pack(side="left")
            tk.Label(row, text=e.base_url, fg="#888", bg=COLORS["panel"],
                     font=f, width=34, anchor="w").pack(side="left")
            if not active:
                tk.Button(row, text="启用", command=lambda id=e.entry_id: self.activate(id),
                          bg=COLORS["blue"], fg="#fff", font=f, relief="flat",
                          padx=10, pady=3).pack(side="left", padx=4)
                tk.Button(row, text="删除", command=lambda id=e.entry_id: self.remove(id),
                          bg="#5a2d2d", fg="#f88", font=f, relief="flat",
                          padx=10, pady=3).pack(side="left", padx=4)

    def activate(self, entry_id):
        from . import configlib
        configlib.switch_to(entry_id)
        self.refresh()
        messagebox.showinfo("已切换", "重启 Claude Desktop 后生效。", parent=self.win)

    def remove(self, entry_id):
        from . import configlib
        configlib.delete_entry(entry_id)
        self.refresh()
