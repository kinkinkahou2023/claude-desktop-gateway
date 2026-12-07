# -*- coding: utf-8 -*-
"""图形化管理器：接入方式、后端预设、上游格式、模型映射、启停、开关机自启。0 命令。"""
from __future__ import annotations

import json
import threading
import tkinter as tk
from tkinter import font as tf, messagebox, ttk

from . import service, theme
from .backends import BACKENDS, FORMATS, by_key, can_direct, fmt_label
from .config import load_profile, save_profile
from .maptable import ModelMapTable, rows_from_mapping_str
from .svcmgr import (GATEWAY_PORT, _arg_from_bat, _maps_from_bat,
                      autostart_bat_content, autostart_enabled,
                      gateway_running, set_autostart, start_gateway, stop_gateway)

MODE_DIRECT = "直连上游（不起网关）"
MODE_GATEWAY = "本地网关（做模型名映射）"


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


def _mapping_from_table(tbl) -> dict[str, str]:
    from . import catalog
    out = {}
    for row in tbl.get_rows():
        cid = catalog.claude_model_for(row.get("tier", ""))
        m = (row.get("model") or "").strip()
        if cid and m:
            out[cid] = m
    return out


def _apply_direct(upstream: str, key: str) -> str:
    """直连模式：把上游写进 Claude Desktop 的 configLibrary，不起任何进程。"""
    from . import catalog, configlib
    try:
        cfg = {
            "inferenceProvider": "gateway",
            "inferenceGatewayBaseUrl": upstream.rstrip("/"),
            "inferenceGatewayAuthScheme": "bearer",
            "inferenceGatewayApiKey": key,
            "inferenceModels": [
                {"name": catalog.claude_model_for(t), "labelOverride": "我的模型",
                 "supports1m": True, "prefer1m": True}
                for t in ("sonnet", "opus", "fable", "haiku")
            ],
            "modelDiscoveryEnabled": False,
        }
        e = configlib.create_entry(f"直连 {upstream}", cfg)
        return f"✅ 已写入 Claude 配置（{e.name}）"
    except Exception as ex:
        return f"❌ 写入失败：{ex!r}"


class Manager:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Claude 网关管理")
        root.geometry("860x780")
        root.minsize(800, 700)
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
        self._build()
        self._tick()

    # ---------------------------------------------------------- 布局
    def _build(self) -> None:
        root = self.root
        tk.Label(root, text="◈  Claude 网关管理",
                 font=tf.Font(size=17, weight="bold"),
                 fg=theme.TEXT, bg=theme.BG).pack(anchor="w", padx=26, pady=(20, 2))
        tk.Label(root, text="接入方式 · 后端预设 · 模型映射 · 启停 · 开关机自启",
                 font=("Segoe UI", 10), fg=theme.TEXT_FAINT,
                 bg=theme.BG).pack(anchor="w", padx=26)

        card = theme.card(root)
        card.pack(fill="x", padx=26, pady=(14, 8))
        ttk.Label(card, text="接入配置", style="Card.TLabel",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16, pady=(12, 4))

        # 接入方式
        r0 = ttk.Frame(card, style="Card.TFrame")
        r0.pack(fill="x", padx=16, pady=3)
        ttk.Label(r0, text="接入方式", style="Card.TLabel").pack(side="left")
        self.mode_box = ttk.Combobox(r0, width=32, state="readonly",
                                    values=[MODE_DIRECT, MODE_GATEWAY])
        self.mode_box.set(MODE_GATEWAY if self.prof.get("mode") != "direct" else MODE_DIRECT)
        self.mode_box.pack(side="left", padx=(8, 0))
        self.mode_box.bind("<<ComboboxSelected>>", lambda e: self._on_mode())

        # 后端预设
        r1 = ttk.Frame(card, style="Card.TFrame")
        r1.pack(fill="x", padx=16, pady=3)
        ttk.Label(r1, text="后端", style="Card.TLabel").pack(side="left")
        self.bk = ttk.Combobox(r1, width=28, state="readonly",
                               values=[b.label for b in BACKENDS])
        cur = self.prof.get("backend", "")
        self.bk.set(next((b.label for b in BACKENDS if b.key == cur), BACKENDS[0].label))
        self.bk.pack(side="left", padx=(8, 0))
        self.bk.bind("<<ComboboxSelected>>", lambda e: self._on_backend())

        # 上游格式
        r2 = ttk.Frame(card, style="Card.TFrame")
        r2.pack(fill="x", padx=16, pady=3)
        ttk.Label(r2, text="上游格式", style="Card.TLabel").pack(side="left")
        self.fmt = ttk.Combobox(r2, width=28, state="readonly",
                                values=[lab for _k, lab in FORMATS])
        curf = self.prof.get("format", "anthropic")
        self.fmt.set(fmt_label(curf))
        self.fmt.pack(side="left", padx=(8, 0))
        self.fmt.bind("<<ComboboxSelected>>", lambda e: self._check_direct())

        # 上游地址
        r3 = ttk.Frame(card, style="Card.TFrame")
        r3.pack(fill="x", padx=16, pady=3)
        ttk.Label(r3, text="上游地址", style="Card.TLabel").pack(side="left")
        self.e_up = ttk.Entry(r3, width=52)
        self.e_up.insert(0, self.prof.get("upstream", ""))
        self.e_up.pack(side="left", padx=(8, 0))
        self.e_up.bind("<KeyRelease>", lambda e: self._check_direct())

        # API Key
        r4 = ttk.Frame(card, style="Card.TFrame")
        r4.pack(fill="x", padx=16, pady=(3, 6))
        ttk.Label(r4, text="API Key", style="Card.TLabel").pack(side="left")
        self.e_key = ttk.Entry(r4, width=52, show="*")
        self.e_key.insert(0, self.prof.get("api_key", ""))
        self.e_key.pack(side="left", padx=(8, 0))

        self.lab_note = ttk.Label(card, text="", style="CardDim.TLabel",
                                  font=("Segoe UI", 9))
        self.lab_note.pack(anchor="w", padx=16, pady=(0, 10))

        # 模型映射
        card2 = theme.card(root)
        card2.pack(fill="both", expand=True, padx=26, pady=(0, 8))
        ttk.Label(card2, text="模型映射", style="Card.TLabel",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=16, pady=(12, 2))
        ttk.Label(card2, text="为 Claude 的四个档位分别指定用哪个模型",
                  style="CardDim.TLabel", font=("Segoe UI", 9)).pack(anchor="w", padx=16)
        self.map_tbl = ModelMapTable(card2, style_prefix="card")
        self.map_tbl.pack(fill="x", padx=16, pady=(8, 6))
        self.map_tbl.set_rows(rows_from_mapping_str(self.prof.get("model_map", "")))
        brow = ttk.Frame(card2, style="Card.TFrame")
        brow.pack(fill="x", padx=16, pady=(0, 12))
        ttk.Button(brow, text="⇩ 获取模型列表", style="TButton",
                   command=self.fetch_models).pack(side="left")

        # 状态
        card3 = theme.card(root)
        card3.pack(fill="x", padx=26, pady=(0, 8))
        self.lab_run = tk.Label(card3, text="服务状态：检查中", bg=theme.SURFACE,
                                fg=theme.TEXT_DIM, anchor="w", padx=16, pady=10)
        self.lab_run.pack(fill="x")
        srow = ttk.Frame(card3, style="Card.TFrame")
        srow.pack(fill="x", padx=16, pady=(0, 10))
        ttk.Checkbutton(srow, text="开机自动启动", variable=self.auto,
                        command=self.toggle_auto).pack(side="left")

        # 按钮
        bot = ttk.Frame(root)
        bot.pack(fill="x", padx=26, pady=(4, 16))
        ttk.Button(bot, text="✓ 应用并生效", style="Primary.TButton",
                   command=self.apply_and_restart).pack(side="left")
        ttk.Button(bot, text="启动服务", style="TButton",
                   command=self.start).pack(side="left", padx=6)
        ttk.Button(bot, text="停止服务", style="TButton",
                   command=self.stop).pack(side="left")
        ttk.Button(bot, text="保存配置", style="TButton",
                   command=self.save).pack(side="left", padx=6)
        ttk.Button(bot, text="重启 Claude", style="TButton",
                   command=self.restart_claude).pack(side="left")
        ttk.Button(bot, text="刷新", style="Ghost.TButton",
                   command=self._tick).pack(side="right")

        self.lab_msg = tk.Label(root, text="", fg=theme.TEXT_DIM, bg=theme.BG, anchor="w")
        self.lab_msg.pack(fill="x", padx=26, pady=(0, 12))

        self._on_mode()

    # ---------------------------------------------------------- 联动
    def _on_backend(self) -> None:
        label = self.bk.get()
        b = next((x for x in BACKENDS if x.label == label), None)
        if b is None:
            return
        self.prof["backend"] = b.key
        if b.default_host:
            self.e_up.delete(0, "end")
            self.e_up.insert(0, f"http://{b.default_host}:{b.default_port}{b.path}")
        self.fmt.set(fmt_label(b.fmt))
        self.prof["format"] = b.fmt
        if b.key_hint and not self.e_key.get().strip():
            self.e_key.delete(0, "end")
            self.e_key.insert(0, b.key_hint)
        self.lab_note.config(text=b.note)
        self._check_direct()

    def _check_direct(self) -> None:
        up = self.e_up.get().strip()
        if not up:
            return
        # 从格式下拉框推断协议
        fmt = "openai" if "OpenAI" in self.fmt.get() else "anthropic"
        ok, why = can_direct(up, fmt)
        self.lab_note.config(text=("✓ " if ok else "⚠ ") + why)
        # Anthropic 格式 + 可直连 -> 自动推荐直连模式
        if ok and fmt == "anthropic" and self.mode_box.get() != MODE_DIRECT:
            self.lab_note.config(
                text="✓ " + why + " —— 建议切到「直连上游」实现零损耗")

    def _on_mode(self) -> None:
        direct = self.mode_box.get() == MODE_DIRECT
        self.prof["mode"] = "direct" if direct else "gateway"
        for _t, disp, real, _v in self.map_tbl.rows:
            try:
                disp.configure(state="disabled" if direct else "normal")
                real.configure(state="disabled" if direct else "normal")
            except Exception:
                pass
        if direct:
            self._check_direct()
        else:
            self.lab_note.config(text="本地网关模式：起 127.0.0.1:18100 做模型名映射")

    def _is_direct(self) -> bool:
        return self.mode_box.get() == MODE_DIRECT

    # ---------------------------------------------------------- 动作
    def _values(self):
        return (self.e_up.get().strip(), self.e_key.get().strip(),
                _mapping_from_table(self.map_tbl))

    def save(self) -> None:
        up, key, mm = self._values()
        self.prof.update({
            "upstream": up, "api_key": key, "mode": self.prof.get("mode", "gateway"),
            "backend": self.prof.get("backend", ""),
            "format": self.prof.get("format", "anthropic"),
            "model_map": ",".join(f"{k}={v}" for k, v in mm.items()),
        })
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

            def w1():
                m = _apply_direct(up, key)
                self.root.after(0, lambda: self.msg.set(
                    m + "  →  点「重启 Claude」生效"))
            threading.Thread(target=w1, daemon=True).start()
            return
        self.msg.set("正在启动网关 ...")
        self.root.update()

        def w2():
            ok = start_gateway(up, key, mm)
            self.root.after(0, lambda: self.msg.set(
                "网关已启动" if ok else "启动失败"))
        threading.Thread(target=w2, daemon=True).start()

    def stop(self) -> None:
        ok = stop_gateway()
        self.msg.set("网关已停止" if ok else "没有找到运行中的网关进程")

    def apply_and_restart(self) -> None:
        """一步到位：保存 -> 写 Claude 配置 / 起网关 -> 重启 Claude。"""
        import subprocess
        import time
        from . import configlib, catalog

        up, key, mm = self._values()
        if not up or not key:
            self.msg.set("请先填上游地址和 API Key")
            return

        self.save()
        self.msg.set("正在应用配置并重启 Claude Desktop ...")
        self.root.update()

        def w():
            try:
                direct = self._is_direct()
                if direct:
                    # 直连：写 Claude 配置（原生 ID）
                    cfg = {
                        "inferenceProvider": "gateway",
                        "inferenceGatewayBaseUrl": up.rstrip("/"),
                        "inferenceGatewayAuthScheme": "bearer",
                        "inferenceGatewayApiKey": key,
                        "inferenceModels": [
                            {"name": catalog.claude_model_for(t),
                             "labelOverride": (disp.get().strip() or t),
                             "supports1m": True, "prefer1m": True}
                            for (t, disp, _real, _v) in self.map_tbl.rows
                        ],
                        "modelDiscoveryEnabled": False,
                    }
                    configlib.create_entry(f"直连 {up}", cfg)
                else:
                    # 网关模式：起网关 + 写指向 18100 的 Claude 配置
                    from .svcmgr import start_gateway
                    start_gateway(up, key, mm)
                    time.sleep(2)
                    cfg = {
                        "inferenceProvider": "gateway",
                        "inferenceGatewayBaseUrl": "http://127.0.0.1:18100",
                        "inferenceGatewayAuthScheme": "bearer",
                        "inferenceGatewayApiKey": "local",
                        "inferenceModels": [
                            {"name": catalog.claude_model_for(t),
                             "labelOverride": (disp.get().strip() or t),
                             "supports1m": True, "prefer1m": True}
                            for (t, disp, _real, _v) in self.map_tbl.rows
                        ],
                        "modelDiscoveryEnabled": False,
                    }
                    configlib.create_entry(f"网关 {up}", cfg)

                time.sleep(1)
                subprocess.run(["taskkill", "/F", "/IM", "claude.exe"],
                               capture_output=True)
                time.sleep(6)
                subprocess.Popen(
                    'cmd /c start "" "shell:AppsFolder\\Claude_pzs8sxrjxfjjc!Claude"',
                    shell=True)
                self.root.after(0, lambda: self.msg.set(
                    "✅ 已应用配置并重启 Claude Desktop"
                    "（首次出现欢迎页时点一下 Continue）"))
            except Exception as ex:
                self.root.after(0, lambda: self.msg.set(f"❌ 应用失败：{ex!r}"))
        threading.Thread(target=w, daemon=True).start()

    def restart_claude(self) -> None:
        import subprocess
        import time
        self.msg.set("正在重启 Claude Desktop ...")
        self.root.update()

        def w():
            subprocess.run(["taskkill", "/F", "/IM", "claude.exe"], capture_output=True)
            time.sleep(6)
            subprocess.Popen(
                "explorer.exe shell:AppsFolder\\\\Claude_pzs8sxrjxfjjc!Claude")
            time.sleep(4)
            self.root.after(0, lambda: self.msg.set(
                "Claude Desktop 已重启（首次可能要点一下 Continue 过引导）"))
        threading.Thread(target=w, daemon=True).start()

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
            messagebox.showwarning("缺少上游地址", "请先填上游地址", parent=self.root)
            return
        self.msg.set("正在获取模型列表 ...")

        def w():
            ids, err = _pull_models(up, key)
            self.root.after(0, lambda: self._fill(ids, err))
        threading.Thread(target=w, daemon=True).start()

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
    import sys
    sys.exit(gui())
