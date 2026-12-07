"""双击 EXE 弹出的图形界面。带参数时仍走 CLI。"""
from __future__ import annotations
import contextlib
import io
import queue
import threading
import tkinter as tk
from tkinter import font as tf, messagebox, simpledialog

from . import cli
from .version import __version__

BG, PANEL, FG, ACC = "#1e1e1e", "#252526", "#d4d4d4", "#4ec9b0"


class App:
    def __init__(self, root):
        self.root = root
        root.title("Claude Desktop Gateway  v" + __version__)
        root.geometry("920x660")
        root.minsize(760, 540)
        root.configure(bg=BG)
        self.q = queue.Queue()
        f1 = tf.Font(size=17, weight="bold")
        fb = tf.Font(size=10, weight="bold")
        self.fm = tf.Font(family="Consolas", size=10)

        head = tk.Frame(root, bg=BG)
        head.pack(fill="x", padx=20, pady=(14, 6))
        tk.Label(head, text="◈  Claude Desktop Gateway", font=f1, fg=ACC, bg=BG).pack(side="left")
        tk.Label(head, text="   把 Claude Desktop 指向你自己的模型", fg="#888", bg=BG).pack(side="left", pady=(8, 0))

        # 主按钮：一键配置（用户只填 LLM 地址，其余全自动）
        big = tk.Frame(root, bg=BG)
        big.pack(fill="x", padx=20, pady=(6, 4))
        tk.Button(big, text="⚡ 一键配置（填 LLM 地址，其余自动搞定）",
                  command=self.wizard, bg=ACC, fg="#101010",
                  font=tf.Font(size=12, weight="bold"), relief="flat",
                  padx=18, pady=12, activebackground="#5fddc4").pack(fill="x")
        tk.Label(big, text="只需本地 LLM 地址（如 http://10.0.0.14:8686），客户端自动转发 + 写配置，无需服务端改任何东西",
                 fg="#888", bg=BG, font=tf.Font(size=9)).pack(pady=(6, 0))

        bar = tk.Frame(root, bg=PANEL, padx=10, pady=8)
        bar.pack(fill="x", padx=20, pady=6)
        for text, key, color in [
            ("查看状态", "status", "#569cd6"),
            ("全链路体检", "doctor", "#569cd6"),
            ("云端接入", "cloud", "#c586c0"),
            ("管理条目", "manage", "#d7ba7d"),
        ]:
            tk.Button(bar, text=text, command=lambda k=key: self.run(k),
                      bg=PANEL, fg=color, font=fb, relief="flat", padx=10, pady=6,
                      activebackground="#2d2d30").pack(side="left", padx=4)

        out = tk.Frame(root, bg=BG)
        out.pack(fill="both", expand=True, padx=20, pady=8)
        self.text = tk.Text(out, bg="#161616", fg=FG, font=self.fm,
                            insertbackground=FG, relief="flat", wrap="word")
        self.text.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(out, command=self.text.yview)
        sb.pack(side="right", fill="y")
        self.text.config(yscrollcommand=sb.set)

        self.status = tk.Label(root, text="就绪 · 点上方按钮开始", fg="#888", bg=BG, anchor="w")
        self.status.pack(fill="x", padx=20, pady=(0, 10))

        self.q = queue.Queue()
        self._poll()
        self.run("status")

    def run(self, key):
        if key == "cloud":
            self.cloud_wizard()
            return
        if key == "manage":
            from .wizard import Manager
            Manager(self.root, self)
            return
        self.status.config(text="运行中: " + key + " ...")
        self.text.delete("1.0", "end")
        threading.Thread(target=self._worker, args=(key,), daemon=True).start()

    def _worker(self, key):
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = cli.main(self._args_for(key))
            self.q.put(("done", buf.getvalue() + "\n[完成]" if code == 0
                        else buf.getvalue() + "\n[退出码 " + str(code) + "]"))
        except SystemExit:
            self.q.put(("done", buf.getvalue() + "\n[结束]"))
        except Exception as e:
            self.q.put(("done", buf.getvalue() + "\n[错误] " + repr(e)))

    def _poll(self):
        try:
            kind, payload = self.q.get_nowait()
            if kind == "done":
                self.text.insert("end", payload)
                self.status.config(text="就绪")
                self.text.see("end")
            elif kind == "setup":
                self.text.insert("end", payload)
                self.status.config(text="就绪")
                self.text.see("end")
        except queue.Empty:
            pass
        self.root.after(150, self._poll)

    def _args_for(self, key):
        from . import configlib
        if key in ("status", "doctor", "list"):
            return [key]
        if key == "prune":
            return ["prune", "--yes"]
        if key == "switch":
            entries = configlib.list_entries()
            ids = "\n".join(e.entry_id[:8] + "  " + (e.name or "?") for e in entries)
            pick = simpledialog.askstring("切换条目",
                    "输入条目 ID 前 8 位：\n\n" + ids, parent=self.root)
            if not pick:
                return ["list"]
            return ["switch", pick.strip()]
        if key == "check":
            url = simpledialog.askstring("网关探测", "网关地址：",
                    initialvalue="https://10.0.0.14:8443", parent=self.root)
            if not url:
                return ["list"]
            k = simpledialog.askstring("API Key", "API Key（可留空）：", parent=self.root) or ""
            return ["check", "--url", url, "--key", k]
        if key == "apply":
            url = simpledialog.askstring("配置网关", "网关地址（不带 /v1）：",
                    initialvalue="https://10.0.0.14:8443", parent=self.root)
            if not url:
                return ["list"]
            k = simpledialog.askstring("API Key", "API Key：", parent=self.root) or ""
            name = simpledialog.askstring("名称", "条目名称：",
                    initialvalue="我的网关", parent=self.root) or "我的网关"
            model = simpledialog.askstring("模型", "模型（anthropic/claude-sonnet-5,1m,label=我的模型）：",
                    initialvalue="anthropic/claude-sonnet-5,1m,label=我的模型", parent=self.root)
            model = model or "anthropic/claude-sonnet-5"
            return ["apply", "--url", url, "--key", k, "--name", name, "--models", model]
        if key == "cloud":
            provider = simpledialog.askstring("云端接入", "厂商（deepseek/openai/moonshot/qwen...）：",
                    initialvalue="deepseek", parent=self.root)
            if not provider:
                return ["list"]
            k = simpledialog.askstring("API Key", "云端 API Key：", parent=self.root) or ""
            return ["cloud", "--provider", provider, "--api-key", k, "--no-write"]
        return ["status"]



    def wizard(self):
        """打开图形向导：填地址 -> 获取模型 -> 映射表 -> 保存。"""
        from .wizard import Wiz
        Wiz(self.root, self)

    def run_models(self, addr, key, name, specs, model_ids):
        """按向导的配置写入：addr 指向服务，specs 是多条模型映射。"""
        def work():
            from . import setup
            try:
                first = specs[0] if specs else "anthropic/claude-sonnet-5"
                r = setup.setup(addr, key, name, first)
                if r["ok"]:
                    # 用向导的多模型列表覆盖刚写入条目的 models
                    import json
                    from . import configlib, models as mdl
                    entry = configlib.GatewayEntry.load(r["entry"])
                    parsed = []
                    for spec in specs:
                        for one in spec.split(","):
                            pass
                        m = mdl.parse_one(spec)
                        parsed.append(m.to_config())
                    # 让实际请求模型名生效：必须写网关能懂的名字
                    # 这里把用户选的 real model 作为 label 保留，ID 用 anthropic/claude-*
                    entry.config["inferenceModels"] = parsed
                    entry.save()
                msg = (f"地址: {r['url']}\n"
                       f"模式: {r['mode']}\n"
                       f"探测: {r['message']}\n"
                       f"模型: {len(specs)} 个\n"
                       f"\n{'✅ 配置完成' if r['ok'] else '❌ 失败'}\n")
                if r["ok"]:
                    msg += "\n重启 Claude Desktop 后生效。"
            except Exception as e:
                msg = f"❌ 错误: {e!r}"
            self.q.put(("setup", msg))
        threading.Thread(target=work, daemon=True).start()


    def cloud_wizard(self):
        """打开云端接入向导。"""
        from .wizard import CloudWiz
        CloudWiz(self.root, self)

    def run_cloud(self, base, key, provider, specs, reals):
        """云端配置：注册持久网关（计划任务，开机自启）+ 写 Claude 配置。"""
        from . import configlib, models as mdl, service
        import sys, time

        def work():
            try:
                listen = "127.0.0.1:18100"
                # 模型名映射：anthropic/claude-xxx=真实模型名
                from . import models as mdl
                map_args = ""
                for spec, real in zip(specs, reals):
                    rid = (spec.split(",")[0] or "").replace("anthropic/", "")
                    if real and rid:
                        map_args += f' --model-map "{rid}={real}"'
                if getattr(sys, "frozen", False):
                    exe = sys.executable
                    args = (f'serve cloud --upstream "{base}" --api-key "{key}" '
                            f'--listen {listen} --passthrough{map_args}')
                else:
                    exe = sys.executable
                    args = (f'-m claude_desktop_gateway.cloudserver --upstream "{base}" '
                            f'--api-key "{key}" --listen {listen} --passthrough{map_args}')
                svc = service.install("cdg-cloud-gateway", exe, args)
                time.sleep(2)

                cfg = {
                    "inferenceProvider": "gateway",
                    "inferenceGatewayBaseUrl": f"http://{listen}",
                    "inferenceGatewayAuthScheme": "bearer",
                    "inferenceGatewayApiKey": "local",
                    "inferenceModels": [],
                    "modelDiscoveryEnabled": False,
                }
                for spec in specs:
                    cfg["inferenceModels"].append(mdl.parse_one(spec).to_config())
                entry = configlib.create_entry(f"云端 {provider}", cfg)

                msg = (f"服务商: {provider}\n"
                       f"上游: {base}\n"
                       f"网关: {listen}（开机自启）\n"
                       f"模型档位: {len(specs)} 个\n\n"
                       f"✅ 配置完成\n重启 Claude Desktop 后生效。\n"
                       f"\n网关服务状态: {svc}\n"
                       f"说明：Claude 只有一个全局网关地址，四个档位都走这个服务商。")
            except Exception as e:
                msg = f"❌ 错误: {e!r}"
            self.q.put(("setup", msg))
        threading.Thread(target=work, daemon=True).start()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
