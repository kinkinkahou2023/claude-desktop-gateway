"""命令行入口。

    cdg status                      # 看当前 Claude Desktop 用的什么网关
    cdg apply --url http://10.0.0.14:8686 --key my-key
    cdg apply --url https://10.0.0.14:8443 --key my-key --name "我的模型"
    cdg list                        # 列出所有配置条目
    cdg switch <entry-id>           # 切换生效条目
    cdg check --url ... --key ...    # 只做连通性 + 协议探测，不改配置
    cdg doctor                      # 全面诊断

    python -m claude_desktop_gateway.forwarder --port 18080 --target 10.0.0.14:8686
    python -m claude_desktop_gateway.tlsproxy --cert c.crt --key c.key
"""

from __future__ import annotations

import argparse
import json
import socket
import ssl
import sys
import urllib.error
import urllib.request
from typing import Any

from . import configlib, models, paths, urlrules
from .version import __version__

DEFAULT_MODELS = ["sonnet", "opus", "fable", "haiku"]


# ---------------------------------------------------------------- 探测
def probe(url: str, api_key: str, timeout: float = 30.0) -> tuple[bool, str]:
    """探测网关：先试 Anthropic Messages API，再试 OpenAI Chat Completions。"""
    errors: list[str] = []

    # --- Anthropic /v1/messages ---
    anthropic_payload = json.dumps({
        "model": "claude-sonnet-5",
        "max_tokens": 16,
        "messages": [{"role": "user", "content": "ping"}],
    }).encode()
    for headers in (
        {"anthropic-version": "2023-06-01", "content-type": "application/json"},
        {"content-type": "application/json"},
    ):
        hdrs = dict(headers)
        if api_key:
            hdrs["x-api-key"] = api_key
            hdrs["authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(
            url.rstrip("/") + "/v1/messages",
            data=anthropic_payload,
            headers=hdrs,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read(400).decode("utf-8", "replace")
                if resp.status < 400:
                    return True, f"Anthropic /v1/messages 可用 (HTTP {resp.status}) {body[:200]}"
                errors.append(f"/v1/messages HTTP {resp.status}: {body[:160]}")
        except urllib.error.HTTPError as e:
            body = e.read(300).decode("utf-8", "replace")
            errors.append(f"/v1/messages HTTP {e.code}: {body[:160]}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"/v1/messages 失败: {e}")

    # --- OpenAI /v1/chat/completions ---
    oai_payload = json.dumps({
        "model": "claude-sonnet-5",
        "max_tokens": 16,
        "messages": [{"role": "user", "content": "ping"}],
    }).encode()
    req = urllib.request.Request(
        url.rstrip("/") + "/v1/chat/completions",
        data=oai_payload,
        headers={
            "content-type": "application/json",
            "authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(400).decode("utf-8", "replace")
            if resp.status < 400:
                return True, f"OpenAI /v1/chat/completions 可用 (HTTP {resp.status}) {body[:200]}"
            errors.append(f"/v1/chat/completions HTTP {resp.status}: {body[:160]}")
    except urllib.error.HTTPError as e:
        body = e.read(300).decode("utf-8", "replace")
        errors.append(f"/v1/chat/completions HTTP {e.code}: {body[:160]}")
    except Exception as e:  # noqa: BLE001
        errors.append(f"/v1/chat/completions 失败: {e}")

    return False, " | ".join(errors)


# ---------------------------------------------------------------- 命令
def cmd_status(_args) -> int:
    d = paths.user_data_dir()
    print(f"Claude Desktop user-data : {d}  ({'存在' if d.exists() else '不存在'})")
    lib = paths.config_library_dir()
    print(f"configLibrary            : {lib}  ({'存在' if lib.exists() else '不存在'})")

    entries = configlib.list_entries()
    if not entries:
        print("\n没有找到任何 configLibrary 条目。")
        print("如果 Claude Desktop 还没启动过，先启动一次让它生成默认条目。")
        return 1

    print(f"\n共 {len(entries)} 个条目：")
    for e in entries:
        applied = " <= 生效" if e.entry_id == (configlib.LibraryMeta.load().applied_id or "") else ""
        print(f"  [{e.entry_id}] {e.name or '(无名)'}{applied}")
        print(f"      url    = {e.base_url or '(未设置)'}")
        print(f"      key    = {'已设置' if e.api_key else '(未设置)'}")
        print(f"      models = {e.models or '(未设置)'}")

    applied = configlib.applied_entry()
    if applied:
        print(f"\n当前生效条目: {applied.name} ({applied.entry_id})")
        print(f"  url = {applied.base_url}")
        verdict = urlrules.explain(applied.base_url) if applied.base_url else "(未设置)"
        print(f"  校验: {verdict}")
    return 0


def cmd_apply(args) -> int:
    try:
        normalized = urlrules.validate_gateway_url(args.url)
    except urlrules.UrlRejected as e:
        print(f"[!] {e.reason}")
        print(f"    URL: {e.url}")
        print(f"    {urlrules.explain(args.url)}")
        return 2

    if args.check:
        ok, detail = probe(normalized, args.key)
        print(f"{'OK' if ok else '[!]'} {normalized}")
        print(f"    {detail}")
        if not ok and not args.force:
            return 3

    try:
        model_list = models.parse(args.models)
    except models.ModelSpecError as e:
        print(f"[!] 模型描述有误: {e}")
        return 2

    cfg: dict[str, Any] = {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": normalized,
        "inferenceGatewayAuthScheme": "bearer",
        "inferenceModels": model_list,
        "modelDiscoveryEnabled": True,
        "coworkEgressAllowedHosts": ["*"],
        # 官方：3p 部署模式，隐藏 claude.ai 登录入口
        "deploymentMode": "3p",
        "disableDeploymentModeChooser": True,
    }
    if args.key:
        cfg["inferenceGatewayApiKey"] = args.key
    if args.prefer_1m:
        cfg["modelPrefer1mContext"] = True
    if args.developer_mode:
        cfg["developerModeEnabled"] = True
    if args.default_effort:
        cfg["defaultModelEffort"] = args.default_effort

    b = configlib.backup("before-apply")
    if b:
        print(f"已备份 -> {b}")

    name = args.name or f"Gateway {normalized}"
    entry = configlib.create_entry(name, cfg, entry_id=args.entry_id)
    print(f"已写入并切换到条目: {entry.name} ({entry.entry_id})")
    print(f"  url = {normalized}")
    print("重启 Claude Desktop 后生效。")
    return 0


def cmd_list(_args) -> int:
    entries = configlib.list_entries()
    if not entries:
        print("没有条目")
        return 1
    meta = configlib.LibraryMeta.load()
    for e in entries:
        mark = " <= 生效" if e.entry_id == meta.applied_id else ""
        print(f"[{e.entry_id}] {e.name}{mark}")
        print(f"    {e.base_url}")
    return 0


def cmd_switch(args) -> int:
    try:
        entry = configlib.switch_to(args.entry_id)
    except KeyError as e:
        print(f"[!] {e}")
        return 1
    print(f"已切换到: {entry.name} ({entry.entry_id})")
    print("重启 Claude Desktop 后生效。")
    return 0


def cmd_check(args) -> int:
    try:
        normalized = urlrules.validate_gateway_url(args.url)
    except urlrules.UrlRejected as e:
        print(f"[!] URL 会被 Claude Desktop 拒绝: {e.reason}")
        print(f"    {urlrules.explain(args.url)}")
        return 2
    ok, detail = probe(normalized, args.key)
    print(f"URL      : {normalized}")
    print(f"URL 校验 : {urlrules.explain(normalized)}")
    print(f"连通性   : {'OK' if ok else '失败'}")
    print(f"    {detail}")
    return 0 if ok else 3


def cmd_doctor(_args) -> int:
    problems = 0

    d = paths.user_data_dir()
    print(f"[1] user-data 目录")
    print(f"    {d}")
    if not d.exists():
        print("    [!] 不存在 —— Claude Desktop 可能没启动过，或装在别的版本上")
        problems += 1
    else:
        print("    OK")

    print(f"[2] configLibrary")
    lib = paths.config_library_dir()
    if not lib.is_dir():
        print(f"    [!] {lib} 不存在")
        problems += 1
    else:
        print(f"    OK  ({lib})")

    print(f"[3] 生效条目")
    applied = configlib.applied_entry()
    if applied is None:
        print("    [!] 没有生效条目")
        problems += 1
    else:
        print(f"    {applied.name} ({applied.entry_id})")
        print(f"    url = {applied.base_url}")
        verdict = urlrules.explain(applied.base_url)
        print(f"    校验 = {verdict}")
        if "会被拒绝" in verdict:
            problems += 1

    print(f"[4] 服务连通性")
    if applied and applied.base_url:
        try:
            normalized = urlrules.normalize_url(applied.base_url)
        except Exception:
            normalized = applied.base_url
        host, port = _host_port(normalized)
        reachable = _tcp_open(host, port)
        print(f"    {host}:{port} {'可达' if reachable else '不可达'}")
        if not reachable:
            problems += 1
            if host in ("127.0.0.1", "localhost"):
                print("    -> loopback 转发器没在跑？见 README 的 loopback 方案")

    print()
    print("结论: " + ("一切正常" if problems == 0 else f"发现 {problems} 个问题"))
    return 0 if problems == 0 else 1


def _host_port(url: str) -> tuple[str, int]:
    from urllib.parse import urlsplit
    p = urlsplit(url)
    return (p.hostname or "", p.port or (443 if p.scheme == "https" else 80))


def _tcp_open(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- 入口
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="cdg",
        description="把 Claude Desktop 指向你自己的模型服务（本地或局域网）",
    )
    ap.add_argument("--version", action="version", version=f"cdg {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status", help="显示当前配置")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("apply", help="写入并启用一个网关条目")
    p.add_argument("--url", required=True, help="网关地址，如 https://10.0.0.14:8443（不带 /v1）")
    p.add_argument("--key", default="", help="API key")
    p.add_argument("--name", help="条目名称")
    p.add_argument(
        "--models",
        default=",".join(DEFAULT_MODELS),
        help=(
            "模型列表，用 ';' 分隔多个模型。单个模型可带选项："
            ",1m (1M上下文) ,1m-extra ,as=claude-sonnet-5 (映射别名) ,"
            "label=显示名 ,effort=max。例：'qwen3.6-35b,1m;my-alias,as=claude-sonnet-5'"
        ),
    )
    p.add_argument("--prefer-1m", action="store_true", help="所有支持 1M 的模型都默认用 1M 窗口")
    p.add_argument("--developer-mode", action="store_true", help="打开 Developer Mode")
    p.add_argument("--default-effort", choices=["low", "medium", "high", "xhigh", "max"],
                   help="默认模型的起始 effort")
    p.add_argument("--entry-id", help="指定条目 id（默认随机 uuid）")
    p.add_argument("--check", action="store_true", help="先探测再写")
    p.add_argument("--force", action="store_true", help="探测失败也照写")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("list", help="列出所有条目")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("switch", help="切换生效条目")
    p.add_argument("entry_id")
    p.set_defaults(func=cmd_switch)

    p = sub.add_parser("check", help="只探测，不改配置")
    p.add_argument("--url", required=True)
    p.add_argument("--key", default="")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("doctor", help="全面诊断")
    p.set_defaults(func=cmd_doctor)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
