"""一键配置：用户只填 LLM 地址，自动搞定其余。

别人的本地 LLM 一般只给 http://10.0.0.14:8686 这种明文地址，
服务端不会做 TLS。本模块全在客户端解决：

  1. 地址已是 https 或 loopback -> 直接写配置
  2. 地址是局域网 http -> 起本地转发器 127.0.0.1:18080 -> 远端，
     再把 Claude 指向 127.0.0.1:18080（命中白名单）

全程零服务端改动、零证书。
"""
from __future__ import annotations
import json
import socket
import subprocess
import sys
import urllib.request
from urllib.parse import urlsplit

from . import configlib, urlrules


def reachable(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def probe(url: str, key: str = "") -> tuple[bool, str]:
    body = json.dumps({"model": "claude-sonnet-5", "max_tokens": 8,
                       "messages": [{"role": "user", "content": "hi"}]}).encode()
    hdr = {"content-type": "application/json", "anthropic-version": "2023-06-01"}
    if key:
        hdr["x-api-key"] = key
        hdr["authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url.rstrip("/") + "/v1/messages",
                                 data=body, headers=hdr, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return True, f"HTTP {r.status}"
    except Exception as e:
        return False, str(e)


def analyze(address: str) -> dict:
    """判断地址该走哪条路。"""
    u = urlrules.normalize_url(address)
    p = urlsplit(u)
    scheme = (p.scheme or "").lower()
    host = p.hostname or ""
    port = p.port or (443 if scheme == "https" else 80)
    loop = urlrules.is_loopback_host(host)
    return {"url": u, "scheme": scheme, "host": host, "port": port,
            "loopback": loop, "needs_forward": (scheme == "http" and not loop)}

def make_config(local_url: str, key: str, name: str, model: str) -> dict:
    return {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": local_url,
        "inferenceGatewayAuthScheme": "bearer",
        "inferenceGatewayApiKey": key,
        "inferenceModels": [model],
        "modelDiscoveryEnabled": False,
    }


def start_forwarder(port: int, target_host: str, target_port: int) -> bool:
    """在后台启动转发器进程。"""
    import subprocess
    listen = f"127.0.0.1:{port}"
    if getattr(sys, "frozen", False):
        # PyInstaller EXE：用 serve forward 子命令，参数是 --listen
        cmd = [sys.executable, "serve", "forward",
               "--listen", listen, "--target", f"{target_host}:{target_port}"]
    else:
        cmd = [sys.executable, "-m", "claude_desktop_gateway.forwarder",
               "--listen", "127.0.0.1", "--port", str(port),
               "--target", f"{target_host}:{target_port}"]
    creation = 0x00000008 if sys.platform == "win32" else 0  # DETACHED_PROCESS
    try:
        subprocess.Popen(cmd, creationflags=creation,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def setup(address: str, key: str = "", name: str = "我的模型",
          model: str = "anthropic/claude-sonnet-5", fwd_port: int = 18080,
          auto_start: bool = True) -> dict:
    """一键配置，返回结果 dict（ok / mode / message / url）。"""
    info = analyze(address)
    if not info["host"]:
        return {"ok": False, "mode": "", "message": "地址无效", "url": ""}

    # 远端不可达就别往下走
    if not reachable(info["host"], info["port"]):
        return {"ok": False, "mode": info["scheme"],
                "message": f"连不上 {info['host']}:{info['port']}，检查地址和服务",
                "url": info["url"]}

    if info["needs_forward"]:
        if auto_start and not reachable("127.0.0.1", fwd_port):
            start_forwarder(fwd_port, info["host"], info["port"])
            # 等转发器起来（最多 5 秒）
            import time
            for _ in range(25):
                if reachable("127.0.0.1", fwd_port):
                    break
                time.sleep(0.2)
        if not reachable("127.0.0.1", fwd_port):
            return {"ok": False, "mode": "", "url": "",
                    "message": f"转发器 127.0.0.1:{fwd_port} 没能启动"}
        local_url = f"http://127.0.0.1:{fwd_port}"
        mode = "loopback 转发（客户端解决，零服务端改动）"
    else:
        local_url = info["url"]
        mode = "直连"

    ok, detail = probe(local_url, key)
    if not ok:
        hint = detail
        if "401" in detail or "Unauthorized" in detail:
            hint = ("API Key 不对或没填。" + detail +
                    "\n请重新点一键配置，API Key 填你 LLM 服务的密钥"
                    "（Strata 一般是 strata-local）。")
        elif "timed out" in detail.lower() or "超时" in detail:
            hint = detail + "\n转发器可能没起来或服务不可达。"
        return {"ok": False, "mode": mode, "url": local_url,
                "message": f"网关不可达，未写入配置：{hint}"}

    cfg = make_config(local_url, key, name, model)
    entry = configlib.create_entry(name, cfg)

    return {"ok": True, "mode": mode, "message": detail,
            "url": local_url, "entry": entry.entry_id,
            "probe_ok": ok}
