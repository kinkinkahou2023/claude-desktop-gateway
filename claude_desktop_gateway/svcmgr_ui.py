# -*- coding: utf-8 -*-
"""图形化管理器：启停服务、开关机自启、模型映射表格。0 命令。"""
from __future__ import annotations

import json
import threading
import tkinter as tk
from tkinter import font as tf, messagebox, ttk

from . import service, theme
from .maptable import ModelMapTable, rows_from_mapping_str
from .svcmgr import (GATEWAY_PORT, autostart_bat_content, autostart_enabled,
                      _arg_from_bat, _maps_from_bat, gateway_running,
                      set_autostart, start_gateway, stop_gateway)
from .config import load_profile, save_profile


def _pull_models(base: str, key: str) -> tuple[list[str], str]:
    import urllib.request
    req = urllib.request.Request(base.rstrip("/") + "/models", headers={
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


def _mapping_from_table(map_tbl) -> dict[str, str]:
    from . import catalog
    out = {}
    for row in map_tbl.get_rows():
        cid = catalog.claude_model_for(row.get("tier", ""))
        m = (row.get("model") or "").strip()
        if cid and m:
            out[cid] = m
    return out


def _apply_direct(upstream: str, key: str) -> str:
    """直连模式：把上游地址写进 Claude Desktop 的 configLibrary。

    不起任何本地进程 —— Claude Desktop 直接连上游。
    适用：上游本身就是 https（局域网 TLS 终结器 / 云端 API）。
    """
    from . import catalog, configlib
    try:
        cfg = {
            "inferenceProvider": "gateway",
            "inferenceGatewayBaseUrl": upstream.rstrip("/"),
            "inferenceGatewayAuthScheme": "bearer",
            "inferenceGatewayApiKey": key,
            "inferenceModels": [
                {"name": catalog.claude_model_for(tier),
                 "labelOverride": label,
                 "supports1m": True, "prefer1m": True}
                for tier, label in (
                    ("sonnet", "我的模型"),
                    ("opus", "我的模型"),
                    ("fable", "我的模型"),
                    ("haiku", "我的模型"),
                )
            ],
            "modelDiscoveryEnabled": False,
        }
        entry = configlib.create_entry(f"直连 {upstream}", cfg)
        return (f"✅ 已写入 Claude 配置：{entry.name}\n"
                f"   地址 {upstream}\n"
                f"   重启 Claude Desktop 后生效")
    except Exception as e:
        return f"❌ 写入失败：{e!r}"


class Manager:
    """管理窗口。"""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Claude 网关管理")
        self.root.geometry("820x700")
        self.root.minsize(760, 620)
        theme.apply(root)

        self.prof = load_profile()
        bat = autostart_bat_content()
        if bat:
            up = _arg_from_bat(bat, "--upstream")
            key = _arg_from_bat(bat, "--api-key")
            mm = _maps_from_bat(bat)
            if up:
                self.prof["upstream"] = up
            if key:
                self.prof["api_key"] = key
            if mm:
                self.prof["model_map"] = mm

        self.msg = tk.StringVar(value="")
        self.auto = tk.BooleanVar(value=autostart_enabled())
        # 模式：direct = Claude 直连上游（不起本地网关）
        #       gateway = 本地网关做模型名映射
        self.mode = tk.StringVar(value=self.prof.get("mode", "gateway"))
        self._build()
        self._tick()

    # ---------------------------------------------------------- 布局
    def _build(self) -> None:
        root = self.root

        tk.Label(root, text="◈  Claude 网关管理",
                 font=tf.Font(size=17, weight="bold"),
                 fg=theme.TEXT, bg=theme.BG).pack(anchor="w", padx=26, pady=(22, 2))
        tk.Label(root, text="启停服务 · 开关机自动启动 · 模型映射",
                 font=("Segoe UI", 10), fg=theme.TEXT_FAINT,
                 bg=theme.BG).pack(anchor="w", padx=26)

        # ---- 上游
        card = theme.card(root)
        card.pack(fill="x", padx=26, pady=(16, 8))
        ttk.Label(card, text="上游配置", style="Card.TLabel",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16, pady=(12, 6))

        r1 = ttk.Frame(card, style="Card.TFrame")
        r1.pack(fill="x", padx=16, pady=4)
        ttk.Label(r1, text="接入方式", style="Card.TLabel").pack(side="left")
        self.mode_box = ttk.Combobox(r1, width=30, state="readonly",
                                    values=["直连上游（不起网关）", "本地网关（做模型名映射）"])
        self.mode_box.set("本地网关（做模型名映射）"
                          if self.mode.get() == "gateway" else "直连上游（不起网关）")
        self.mode_box.pack(side="left", padx=(8, 0))
        self.mode_box.bind("<<ComboboxSelected>>", lambda e: self._on_mode())

        r1b = ttk.Frame(card, style="Card.TFrame")
        r1b.pack(fill="x", padx=16, pady=4)
        ttk.Label(r1b, text="上游地址", style="Card.TLabel").pack(side="left")
        self.e_up = ttk.Entry(r1b, width=54)
        self.e_up.insert(0, self.prof.get("upstream", ""))
        self.e_up.pack(side="left", padx=(8, 0))

        r2 = ttk.Frame(card, style="Card.TFrame")
        r2.pack(fill="x", padx=16, pady=4)
        ttk.Label(r2, text="API Key", style="Card.TLabel").pack(side="left")
        self.e_key = ttk.Entry(r2, width=54, show="*")
        self.e_key.insert(0, self.prof.get("api_key", ""))
        self.e_key.pack(side="left", padx=(8, 0))

        # ---- 模型映射表格
        card2 = theme.card(root)
        card2.pack(fill="both", expand=True, padx=26, pady=(0, 8))
        ttk.Label(card2, text="模型映射", style="Card.TLabel",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16, pady=(12, 2))
        ttk.Label(card2, text="为 Claude 的四个档位分别指定用哪个云端模型",
                  style="CardDim.TLabel",
                  font=("Segoe UI", 9)).pack(anchor="w", padx=16)

        self.map_tbl = ModelMapTable(card2, style_prefix="card")
        self.map_tbl.pack(fill="x", padx=16, pady=(8, 6))
        self.map_tbl.set_rows(rows_from_mapping_str(self.prof.get("model_map", "")))

        brow = ttk.Frame(card2, style="Card.TFrame")
        brow.pack(fill="x", padx=16, pady=(0, 12))
        ttk.Button(brow, text="⇩ 获取模型列表", style="TButton",
                   command=self.fetch_models).pack(side="left")

        # ---- 状态
        card3 = theme.card(root)
        card3.pack(fill="x", padx=26, pady=(0, 8))
        self.lab_run = tk.Label(card3, text="服务状态：检查中", bg=theme.SURFACE,
                                fg=theme.TEXT_DIM, anchor="w", padx=16, pady=12)
        self.lab_run.pack(fill="x")
        srow = ttk.Frame(card3, style="Card.TFrame")
        srow.pack(fill="x", padx=16, pady=(0, 12))
        ttk.Checkbutton(srow, text="开机自动启动", variable=self.auto,
                        command=self.toggle_auto).pack(side="left")

        # ---- 按钮
        bot = ttk.Frame(root)
        bot.pack(fill="x", padx=26, pady=(6, 18))
        ttk.Button(bot, text="启动服务", style="Primary.TButton",
                   command=self.start).pack(side="left")
        ttk.Button(bot, text="停止服务", style="TButton",
                   command=self.stop).pack(side="left", padx=8)
        ttk.Button(bot, text="保存配置", style="TButton",
                   command=self.save).pack(side="left")
        ttk.Button(bot, text="刷新", style="Ghost.TButton",
                   command=self._tick).pack(side="right")

        self.lab_msg = tk.Label(root, text="", fg=theme.TEXT_DIM, bg=theme.BG, anchor="w")
        self.lab_msg.pack(fill="x", padx=26, pady=(0, 14))

    # ---------------------------------------------------------- 模式
    def _on_mode(self) -> None:
        """切换接入方式：直连 / 本地网关。"""
        direct = self.mode_box.get().startswith("直连")
        self.mode.set("direct" if direct else "gateway")
        # 直连模式不需要模型映射表
        state = "disabled" if direct else "normal"
        for _t, disp, real, _v in self.map_tbl.rows:
            try:
                disp.configure(state=state)
                real.configure(state="disabled" if direct else "normal")
            except Exception:
                pass
        self.msg.set("已切换为「直连上游」：Claude 直接连上游，不起本地网关"
                     if direct else "已切换为「本地网关」：起 18100 做模型名映射")

    def _is_direct(self) -> bool:
        return self.mode_box.get().startswith("直连")

    # ---------------------------------------------------------- 动作
    def _values(self) -> tuple[str, str, dict[str, str]]:
        return (self.e_up.get().strip(),
                self.e_key.get().strip(),
                _mapping_from_table(self.map_tbl))

    def save(self) -> None:
        up, key, mm = self._values()
        self.prof.update({"upstream": up, "api_key": key, "mode": self.mode.get(),
                          "model_map": ",".join(f"{k}={v}" for k, v in mm.items())})
        save_profile(self.prof)
        self.msg.set("配置已保存")

    def start(self) -> None:
        up, key, mm = self._values()
        if not up or not key:
            self.msg.set("请先填上游地址和 API Key")
            return

        if self._is_direct():
            self.msg.set("正在写入 Claude 配置 ...")
            self.root.update()

            def work2():
                msg = _apply_direct(up, key)
                self.root.after(0, lambda: self.msg.set(msg))
            threading.Thread(target=work2, daemon=True).start()
            return

        self.msg.set("正在启动网关 ...")
        self.root.update()

        def work():
            ok = start_gateway(up, key, mm)
            self.root.after(0, lambda: self.msg.set(
                "网关已启动" if ok else "启动失败"))
        threading.Thread(target=work, daemon=True).start()

    def stop(self) -> None:
        ok = stop_gateway()
        self.msg.set("网关已停止" if ok else "没有找到运行中的网关进程")

    def toggle_auto(self) -> None:
        up, key, mm = self._values()
        self.save()
        if self.auto.get():
            r = set_autostart(True, up, key, mm)
            self.msg.set(f"开机自启已开启（{r}）")
        else:
            service.remove("cdg-cloud-gateway")
            self.msg.set("开机自启已关闭")

    def fetch_models(self) -> None:
        up = self.e_up.get().strip()
        key = self.e_key.get().strip()
        if not up:
            messagebox.showwarning("缺少上游地址",
                                   "请先填上游地址", parent=self.root)
            return
        self.msg.set("正在获取模型列表 ...")

        def work():
            ids, err = _pull_models(up, key)
            self.root.after(0, lambda: self._fill(ids, err))
        threading.Thread(target=work, daemon=True).start()

    def _fill(self, ids: list[str], err: str) -> None:
        if err:
            messagebox.showerror("获取失败", err, parent=self.root)
            self.msg.set("获取模型列表失败")
            return
        self.map_tbl.set_models(ids)
        self.map_tbl.defaults(ids)
        self.msg.set(f"✓ 找到 {len(ids)} 个模型，已填入表格")

    def _tick(self) -> None:
        running = gateway_running()
        self.lab_run.config(
            text=f"服务状态：{'● 运行中' if running else '○ 未运行'}"
                 f"   （127.0.0.1:{GATEWAY_PORT}）",
            fg=theme.OK if running else theme.TEXT_DIM)
        self.root.after(2000, self._tick)


def gui() -> int:
    root = tk.Tk()
    Manager(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(gui())
