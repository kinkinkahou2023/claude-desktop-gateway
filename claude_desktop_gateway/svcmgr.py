# -*- coding: utf-8 -*-
"""服务与开机自启管理 + 图形化界面。

三样东西：
1. 云端网关（本机）          —— serve cloud
2. 局域网 TLS 终结器（服务器）—— 8443
3. 开机自启                —— 启动文件夹 .bat
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import service, theme

GATEWAY_PORT = 18100
TLS_PORT = 8443


# ---------------------------------------------------------------- 命令
def _exe() -> str:
    return sys.executable if getattr(sys, "frozen", False) else ""


def gateway_cmd(upstream: str, api_key: str, model_map: dict[str, str],
                passthrough: bool = True) -> list[str]:
    listen = f"127.0.0.1:{GATEWAY_PORT}"
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "serve", "cloud", "--upstream", upstream,
               "--api-key", api_key, "--listen", listen]
    else:
        cmd = [sys.executable, "-m", "claude_desktop_gateway.cli", "serve", "cloud",
               "--upstream", upstream, "--api-key", api_key, "--listen", listen]
    if passthrough:
        cmd.append("--passthrough")
    for k, v in model_map.items():
        cmd += ["--model-map", f"{k}={v}"]
    return cmd


def port_listening(port: int, host: str = "127.0.0.1") -> bool:
    import socket
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


def gateway_running() -> bool:
    return port_listening(GATEWAY_PORT)


def stop_gateway() -> bool:
    killed = False
    try:
        out = subprocess.run(
            ["wmic", "process", "where", "CommandLine like '%serve cloud%'",
             "get", "ProcessId"],
            capture_output=True, text=True, errors="replace", timeout=15).stdout
        for line in out.splitlines():
            line = line.strip()
            if line.isdigit():
                try:
                    subprocess.run(["taskkill", "/F", "/PID", str(line)],
                                   capture_output=True, timeout=10)
                    killed = True
                except Exception:
                    pass
    except Exception:
        pass
    return killed


def start_gateway(upstream: str, api_key: str, model_map: dict[str, str],
                  passthrough: bool = True) -> bool:
    cmd = gateway_cmd(upstream, api_key, model_map, passthrough)
    try:
        creation = 0x00000008 if sys.platform == "win32" else 0
        subprocess.Popen(cmd, creationflags=creation,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def autostart_enabled(name: str = "cdg-cloud-gateway") -> bool:
    return service._bat_path(name).exists()


def set_autostart(enable: bool, upstream: str = "", api_key: str = "",
                   model_map: dict[str, str] | None = None,
                   passthrough: bool = True,
                   name: str = "cdg-cloud-gateway") -> str:
    if not enable:
        return service.remove(name)
    if not upstream or not api_key:
        return "缺少上游地址或 API Key"
    cmd = gateway_cmd(upstream, api_key, model_map or {}, passthrough)
    args = " ".join(cmd[1:] if getattr(sys, "frozen", False) else cmd[3:])
    return service.install(name, cmd[0], args)


def autostart_bat_content(name: str = "cdg-cloud-gateway") -> str:
    p = service._bat_path(name)
    if p.exists():
        try:
            return p.read_text(encoding="gbk", errors="replace")
        except Exception:
            return ""
    return ""


def _arg_from_bat(bat: str, flag: str) -> str:
    import re
    m = re.search(re.escape(flag) + r'\s+"?([^"\s]+)"?', bat)
    return m.group(1) if m else ""


def _maps_from_bat(bat: str) -> str:
    import re
    pairs = re.findall(r'--model-map\s+"?([^"\s]+)"?', bat)
    out = []
    for p in pairs:
        if "=" in p and p not in out:
            out.append(p)
    return ",".join(out)
