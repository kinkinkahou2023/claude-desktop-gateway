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
import sys
import urllib.error
import urllib.request
from typing import Any

from . import configlib, models, paths, urlrules, ui
from .ui import S
from .version import __version__

DEFAULT_MODELS = ["sonnet", "opus", "fable", "haiku"]


# ---------------------------------------------------------------- 探测
def probe(url: str, api_key: str, timeout: float = 30.0) -> tuple[bool, str, str]:
    """探测网关：先试 Anthropic Messages API，再试 OpenAI Chat Completions。

    返回 (是否可用, 命中的协议, 详情)。
    """
    errors: list[str] = []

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
                    return True, "Anthropic Messages API", f"HTTP {resp.status}  {body[:160]}"
                errors.append(f"/v1/messages HTTP {resp.status}: {body[:140]}")
        except urllib.error.HTTPError as e:
            body = e.read(300).decode("utf-8", "replace")
            errors.append(f"/v1/messages HTTP {e.code}: {body[:140]}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"/v1/messages 失败: {e}")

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
                return True, "OpenAI Chat Completions", f"HTTP {resp.status}  {body[:160]}"
            errors.append(f"/v1/chat/completions HTTP {resp.status}: {body[:140]}")
    except urllib.error.HTTPError as e:
        body = e.read(300).decode("utf-8", "replace")
        errors.append(f"/v1/chat/completions HTTP {e.code}: {body[:140]}")
    except Exception as e:  # noqa: BLE001
        errors.append(f"/v1/chat/completions 失败: {e}")

    return False, "", " | ".join(errors)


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


def _verdict_for(url: str) -> tuple[bool, str]:
    """返回 (能否被 Claude 接受, 解释)。"""
    try:
        urlrules.validate_gateway_url(url)
    except urlrules.UrlRejected as e:
        return False, e.reason
    return True, urlrules.explain(url)


# ---------------------------------------------------------------- 命令
def cmd_status(_args) -> int:
    ui.banner("Claude Desktop Gateway", f"v{__version__}")

    d = paths.user_data_dir()
    ui.section("环境")
    ui.kv("user-data", str(d))
    if d.exists():
        ui.ok(f"目录存在")
    else:
        ui.fail("目录不存在 —— Claude Desktop 可能没启动过，或装的是别的版本")
        ui.bullet("启动一次 Claude Desktop 再运行本命令")

    lib = paths.config_library_dir()
    ui.kv("configLibrary", str(lib))
    ui.kv("存在", "是" if lib.is_dir() else "否")

    entries = configlib.list_entries()
    if not entries:
        ui.section("配置条目")
        ui.warn("没有找到任何 configLibrary 条目")
        return 1

    meta = configlib.LibraryMeta.load()
    ui.section(f"配置条目 ({len(entries)})")
    rows = []
    for e in entries:
        applied = e.entry_id == meta.applied_id
        chip = ui.status_chip("生效中", True) if applied else S.gray_d("        ")
        rows.append([
            chip,
            S.white(e.name or "(无名)"),
            ui.truncate(e.base_url or "(未设置)", 42),
            S.gray(str(len(e.models))),
        ])
    ui.table(rows, headers=["", "名称", "网关地址", "模型"])

    applied = configlib.applied_entry()
    if applied:
        ui.section("当前生效")
        ui.kv("条目", f"{applied.name}  {S.gray_d('(' + applied.entry_id + ')')}")
        ui.kv("网关地址", S.cyan(applied.base_url or "(未设置)"))

        accepted, why = _verdict_for(applied.base_url)
        if accepted:
            ui.kv("URL 校验", ui.status_chip("通过", True) + "  " + S.gray(why))
        else:
            ui.kv("URL 校验", ui.status_chip("会被拒绝", False))
            for line in ui.wrap(why):
                print(S.yellow(line))

        ui.kv("API key", ui.masked(applied.api_key))
        ui.kv("鉴权方式", applied.config.get("inferenceGatewayAuthScheme", "bearer"))
        ui.kv("模型", ", ".join(_model_names(applied.models)) or "(未设置)")

        if applied.base_url:
            host, port = _host_port(applied.base_url)
            reachable = _tcp_open(host, port)
            ui.kv("连通性", f"{host}:{port}  " +
                  (ui.status_chip("可达", True) if reachable
                   else ui.status_chip("不可达", False)))

    ui.rule()
    print()
    return 0


def _model_names(models_list: list[Any]) -> list[str]:
    out = []
    for m in models_list or []:
        if isinstance(m, str):
            out.append(m)
        elif isinstance(m, dict):
            n = m.get("name", "?")
            if m.get("supports1m"):
                n += " (1M)"
            if m.get("labelOverride"):
                n = f"{m['labelOverride']} [{n}]"
            out.append(n)
    return out


def cmd_apply(args) -> int:
    ui.banner("应用网关配置", "写入 configLibrary 并切换为生效条目")

    ui.section("1/3  校验 URL")
    accepted, why = _verdict_for(args.url)
    if not accepted:
        ui.fail(why)
        ui.kv("你的 URL", args.url)
        print()
        ui.step("Claude 的规则：https 放行任意主机；http 只放行 127.0.0.1 / localhost / [::1]")
        print()
        ui.section("可选方案")
        ui.bullet("A  服务端加 TLS → 改用 https://<host>:<port>（真·直连）")
        ui.bullet("   python -m claude_desktop_gateway.tlsproxy --cert server.pem --key server.key")
        ui.bullet("B  客户端 loopback 转发器 → 用 http://127.0.0.1:<port>")
        ui.bullet("   python -m claude_desktop_gateway.forwarder --port 18080 --target <host>:<port>")
        return 2
    normalized = urlrules.normalize_url(args.url)
    ui.kv("URL", S.cyan(normalized))
    ui.kv("判定", ui.status_chip("通过", True) + "  " + S.gray(why))

    ui.section("2/3  探测网关")
    ok_probe, proto, detail = probe(normalized, args.key)
    if ok_probe:
        ui.ok(f"{proto}  {S.gray_d(ui.truncate(detail, 60))}")
    else:
        ui.fail("网关探测失败")
        for line in ui.wrap(detail):
            print(S.gray(line))
        if not args.force:
            print()
            ui.warn("探测未通过。确认无误可加 --force 强制写入。")
            return 3

    ui.section("3/3  写入配置")
    try:
        model_list = models.parse(args.models)
        specs = [models.parse_one(s.strip()) for s in args.models.split(";") if s.strip()]
    except models.ModelSpecError as e:
        ui.fail(f"模型描述有误：{e}")
        return 2

    for w in models.check_picker_visible(specs):
        ui.warn(w)
        print()

    b = configlib.backup("before-apply")
    if b:
        ui.ok(f"已备份 → {b}")

    # ----------------------------------------------------------------
    # 默认只写这 6 个键。
    #
    # 重要：多写键会让 Claude Desktop 弹「Configuration may need attention」。
    # 实测（Claude Desktop 18.35363.2.0）：下面这 6 个是「干净」的最小集，
    # 加上 deploymentMode / modelPrefer1mContext / developerModeEnabled /
    # coworkEgressAllowedHosts 之后警告就出现了。
    # 所以其余键一律做成显式开关，让默认路径一定是可用的。
    # ----------------------------------------------------------------
    cfg: dict[str, Any] = {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": normalized,
        "inferenceGatewayAuthScheme": "bearer",
        "inferenceModels": model_list,
        # 显式给了模型列表就关闭自动发现：
        # 官方文档说「每个条目都是完整模型 ID 时，app 会自动跳过 /v1/models」。
        # 开着发现而网关返回的是非 Claude 模型名时，会被过滤成 0 个可用模型。
        "modelDiscoveryEnabled": False,
    }
    if args.key:
        cfg["inferenceGatewayApiKey"] = args.key

    # ---- 以下都是可选开关，默认不写 ----
    if args.deployment_3p:
        cfg["deploymentMode"] = "3p"
        cfg["disableDeploymentModeChooser"] = True
    if args.egress_all:
        cfg["coworkEgressAllowedHosts"] = ["*"]
    if args.prefer_1m:
        cfg["modelPrefer1mContext"] = True
    if args.developer_mode:
        cfg["developerModeEnabled"] = True
    if args.default_effort:
        cfg["defaultModelEffort"] = args.default_effort

    name = args.name or f"Gateway {normalized}"
    entry = configlib.create_entry(name, cfg, entry_id=args.entry_id)

    ui.ok(f"条目已创建并切换：{S.white(entry.name)}")
    ui.kv("条目 ID", entry.entry_id)
    ui.kv("网关地址", S.cyan(normalized))
    ui.kv("模型", ", ".join(_model_names(model_list)))
    if args.prefer_1m:
        ui.kv("1M 上下文", ui.status_chip("已开启", True))
    if args.developer_mode:
        ui.kv("Developer Mode", ui.status_chip("已开启", True))

    ui.rule()
    print()
    ui.step("重启 Claude Desktop 后生效。")
    print()
    return 0


def cmd_list(_args) -> int:
    entries = configlib.list_entries()
    if not entries:
        ui.banner("配置条目")
        ui.warn("没有条目")
        return 1
    ui.banner("配置条目", f"共 {len(entries)} 个")
    meta = configlib.LibraryMeta.load()
    rows = []
    for e in entries:
        applied = e.entry_id == meta.applied_id
        chip = ui.status_chip("生效中", True) if applied else S.gray_d("        ")
        rows.append([chip, S.white(e.name or "(无名)"), e.entry_id,
                     ui.truncate(e.base_url, 40)])
    ui.table(rows, headers=["", "名称", "条目 ID", "网关地址"])
    print()
    return 0


def cmd_switch(args) -> int:
    try:
        entry = configlib.switch_to(args.entry_id)
    except KeyError as e:
        ui.banner("切换条目")
        ui.fail(str(e))
        return 1
    ui.banner("切换条目")
    ui.ok(f"已切换到 {S.white(entry.name)}")
    ui.kv("条目 ID", entry.entry_id)
    ui.kv("网关地址", S.cyan(entry.base_url))
    print()
    ui.step("重启 Claude Desktop 后生效。")
    print()
    return 0


def cmd_remove(args) -> int:
    """删除条目（不能删正在生效的）。"""
    ui.banner("删除条目")
    meta = configlib.LibraryMeta.load()
    if args.entry_id == meta.applied_id:
        ui.fail("这个条目正在生效，不能删。先 switch 到别的条目。")
        return 1
    entry = configlib.GatewayEntry.load(args.entry_id)
    if entry is None:
        ui.fail(f"没有这个条目: {args.entry_id}")
        return 1

    ui.kv("名称", entry.name)
    ui.kv("网关", entry.base_url)
    if not args.yes:
        ans = input("  确认删除？[y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            ui.warn("已取消")
            return 1

    configlib.delete_entry(args.entry_id)
    ui.ok(f"已删除 {entry.name}")
    print()
    return 0


def cmd_prune(args) -> int:
    """删除重复条目，只保留当前生效的和每个 (name,url) 组合里最新的一个。"""
    ui.banner("清理重复条目")
    meta = configlib.LibraryMeta.load()
    entries = configlib.list_entries()

    keep: set[str] = set()
    if meta.applied_id:
        keep.add(meta.applied_id)

    seen: dict[tuple[str, str], str] = {}
    for e in sorted(entries, key=lambda x: x.entry_id, reverse=True):
        if e.entry_id in keep:
            continue
        key = (e.name, e.base_url)
        if key in seen:
            continue
        seen[key] = e.entry_id
        keep.add(e.entry_id)

    doomed = [e for e in entries if e.entry_id not in keep]
    if not doomed:
        ui.ok("没有重复条目")
        return 0

    rows = [[S.gray(e.entry_id[:8]), e.name, ui.truncate(e.base_url, 36)]
            for e in doomed]
    ui.table(rows, headers=["ID", "名称", "网关"])
    print()

    if not args.yes:
        ans = input(f"  删除这 {len(doomed)} 个？[y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            ui.warn("已取消")
            return 1

    for e in doomed:
        configlib.delete_entry(e.entry_id)
    ui.ok(f"已删除 {len(doomed)} 个，保留 {len(keep)} 个")
    print()
    return 0


def cmd_check(args) -> int:
    ui.banner("网关探测")
    accepted, why = _verdict_for(args.url)
    normalized = urlrules.normalize_url(args.url)

    ui.section("URL 校验")
    ui.kv("URL", normalized)
    if accepted:
        ui.kv("判定", ui.status_chip("通过", True) + "  " + S.gray(why))
    else:
        ui.kv("判定", ui.status_chip("会被拒绝", False))
        for line in ui.wrap(why):
            print(S.yellow(line))

    ui.section("连通性")
    host, port = _host_port(normalized)
    ui.kv("TCP", f"{host}:{port}  " +
          (ui.status_chip("可达", True) if _tcp_open(host, port)
           else ui.status_chip("不可达", False)))

    ui.section("协议")
    ok_probe, proto, detail = probe(normalized, args.key)
    if ok_probe:
        ui.ok(proto)
        for line in ui.wrap(detail):
            print(S.gray_d(line))
    else:
        ui.fail("探测失败")
        for line in ui.wrap(detail):
            print(S.gray(line))

    ui.rule()
    print()
    return 0 if (accepted and ok_probe) else 3


def cmd_doctor(_args) -> int:
    ui.banner("诊断", "Claude Desktop → 网关 全链路体检")
    problems = 0

    ui.section("1  user-data 目录")
    d = paths.user_data_dir()
    ui.kv("路径", str(d))
    if not d.exists():
        ui.fail("不存在 —— Claude Desktop 没启动过？")
        problems += 1
    else:
        ui.ok("存在")

    ui.section("2  configLibrary")
    lib = paths.config_library_dir()
    ui.kv("路径", str(lib))
    if not lib.is_dir():
        ui.fail("不存在")
        problems += 1
    else:
        ui.ok("存在")

    ui.section("3  生效条目")
    applied = configlib.applied_entry()
    if applied is None:
        ui.fail("没有生效条目")
        problems += 1
    else:
        ui.ok(f"{applied.name}  {S.gray_d(applied.entry_id)}")
        ui.kv("网关地址", S.cyan(applied.base_url))
        accepted, why = _verdict_for(applied.base_url)
        if accepted:
            ui.kv("URL 校验", ui.status_chip("通过", True))
        else:
            ui.kv("URL 校验", ui.status_chip("会被拒绝", False))
            for line in ui.wrap(why):
                print(S.yellow(line))
            problems += 1

    ui.section("4  服务连通性")
    if applied and applied.base_url:
        normalized = urlrules.normalize_url(applied.base_url)
        host, port = _host_port(normalized)
        reachable = _tcp_open(host, port)
        ui.kv("TCP", f"{host}:{port}  " +
              (ui.status_chip("可达", True) if reachable
               else ui.status_chip("不可达", False)))
        if not reachable:
            problems += 1
            if host in ("127.0.0.1", "localhost"):
                ui.bullet("loopback 转发器没在跑？见 README 方案 B")

        ui.section("5  协议探测")
        ok_probe, proto, detail = probe(normalized, applied.api_key, timeout=20)
        if ok_probe:
            ui.ok(proto)
        else:
            ui.fail("探测失败")
            for line in ui.wrap(detail):
                print(S.gray(line))
            problems += 1

        ui.section("6  模型选择器")
        discovery = applied.config.get("modelDiscoveryEnabled")
        models_list = applied.models
        ui.kv("自动发现", "开" if discovery else "关")
        ui.kv("显式模型", ", ".join(_model_names(models_list)) or "(无)")
        if discovery and models_list:
            ui.warn("同时开着自动发现和显式列表")
            ui.bullet("若网关 /v1/models 返回的不是 Claude 模型名，会被过滤成 0 个可用模型，")
            ui.bullet("模型选择器就是空的。关掉自动发现（不加 --discovery）即可。")
            problems += 1
        if not discovery and not models_list:
            ui.fail("既没有显式模型列表，也没开自动发现 —— 模型选择器会是空的")
            problems += 1
        if not problems:
            ui.ok("配置看起来正常")

    ui.rule()
    print()
    if problems == 0:
        ui.ok("一切正常")
    else:
        ui.fail(f"发现 {problems} 个问题")
    print()
    return 0 if problems == 0 else 1


def cmd_cloud(args) -> int:
    """云端 LLM 接入：起协议转换网关 + 写入 Claude Desktop 配置。"""
    provider = args.provider.lower() if args.provider else ""
    base = args.upstream or (urlrules.provider_base_url(provider) if provider else "")
    if not base:
        ui.banner("云端 LLM 接入")
        ui.fail("需要 --provider 或 --upstream")
        ui.section("已知厂商")
        rows = []
        for name, p in urlrules.list_providers():
            rows.append([S.white(name), p["base_url"], p["format"], p["auth"]])
        ui.table(rows, headers=["厂商", "base URL", "协议", "鉴权"])
        print()
        ui.step("例：cdg cloud --provider deepseek --api-key sk-xxx")
        print()
        return 2

    fmt = args.format or (urlrules.CLOUD_PROVIDERS.get(provider, {}).get("format")
                          or urlrules.detect_format(base))
    auth = args.auth or (urlrules.CLOUD_PROVIDERS.get(provider, {}).get("auth") or "bearer")

    ui.banner("云端 LLM 接入", "Anthropic ↔ OpenAI 协议转换")
    ui.section("上游")
    ui.kv("地址", S.cyan(base))
    ui.kv("协议", fmt)
    ui.kv("鉴权", auth)
    if provider:
        ui.kv("厂商", provider)

    if args.list_models:
        ui.section("上游模型")
        ok_probe, _, detail = _list_upstream_models(base, args.api_key, auth)
        if ok_probe:
            for line in detail.splitlines():
                print("    " + S.gray(line))
        else:
            ui.fail("拉取失败")
            for line in ui.wrap(detail):
                print(S.gray(line))
        print()
        return 0

    if not args.api_key:
        ui.fail("需要 --api-key")
        return 2

    host, _, port = args.listen.rpartition(":")
    host = host or "127.0.0.1"
    local = f"http://{host}:{port}"

    ui.section("本地网关")
    ui.kv("监听", S.cyan(local))
    ui.kv("Claude 侧路径", "/v1/messages")
    ui.kv("OpenAI 侧路径", "/v1/chat/completions（直通，方便别的客户端也能用）")

    ui.section("连通性")
    ok_probe, proto, detail = probe(base, args.api_key, timeout=20)
    if ok_probe:
        ui.ok(f"{proto}  {S.gray_d(ui.truncate(detail, 50))}")
    else:
        ui.warn("上游探测失败（不一定是问题，有些网关只支持 /v1/models）")
        for line in ui.wrap(detail):
            print(S.gray_d(line))

    if not args.no_write:
        ui.section("写入 Claude Desktop")
        model_list = models.parse(args.models)
        # 最小集，理由同 apply
        cfg: dict[str, Any] = {
            "inferenceProvider": "gateway",
            "inferenceGatewayBaseUrl": local,
            "inferenceGatewayAuthScheme": "bearer",
            "inferenceGatewayApiKey": "local",
            "inferenceModels": model_list,
            "modelDiscoveryEnabled": False,
        }
        if args.prefer_1m:
            cfg["modelPrefer1mContext"] = True
        b = configlib.backup("before-cloud")
        if b:
            ui.ok(f"已备份 → {b}")
        name = args.name or f"{provider or '云端'} ({base})"
        entry = configlib.create_entry(name, cfg)
        ui.ok(f"条目已创建并切换：{S.white(entry.name)}")
        ui.kv("条目 ID", entry.entry_id)
        ui.kv("网关地址", S.cyan(local))
        ui.kv("模型", ", ".join(_model_names(model_list)))

    ui.rule()
    print()
    if not args.no_write:
        ui.step("启动转换网关：")
        print()
        print(f"      {S.white('python -m claude_desktop_gateway.cloudserver')} "
              f"{S.gray(f'--upstream {base} --api-key *** --auth {auth} --listen {args.listen}')}")
        print()
        ui.step("然后重启 Claude Desktop。")
    else:
        ui.step("启动转换网关：")
        print()
        print(f"      {S.white('python -m claude_desktop_gateway.cloudserver')} "
              f"{S.gray(f'--upstream {base} --api-key *** --auth {auth} --listen {args.listen}')}")
    print()
    return 0


def _list_upstream_models(base: str, api_key: str, auth: str) -> tuple[bool, str, str]:
    """拉上游 /v1/models 列表。"""
    url = base.rstrip("/")
    if not url.endswith("/v1") and "/v1/models" not in url:
        url += "/v1"
    url += "/models"
    headers = {"content-type": "application/json"}
    if api_key:
        if auth == "x-api-key":
            headers["x-api-key"] = api_key
        else:
            headers["authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return False, "", f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001
        return False, "", str(e)
    items = data.get("data") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return False, "", "响应里没有 data 数组"
    lines = [str(it.get("id")) for it in items if isinstance(it, dict)]
    return True, "", "\n".join(lines[:60]) if lines else "(空列表)"


def cmd_serve(args) -> int:
    """运行服务：cloud / tls / forward / cert。"""
    from . import cloudgw, cloudserver, forwarder, tlsproxy

    what = args.what

    if what == "cert":
        from . import mkcert
        argv = []
        for h in (args.host or []):
            argv += ["--host", h]
        argv += ["--out-dir", args.out_dir or ".", "--days", str(args.days)]
        return mkcert.main(argv)

    if what == "cloud":
        if not args.upstream:
            ui.banner("云端网关")
            ui.fail("需要 --upstream，例如 https://api.deepseek.com/v1")
            ui.step("也可以先用 cdg cloud --provider deepseek --api-key sk-xxx 生成配置")
            return 2
        if not args.api_key:
            ui.fail("需要 --api-key")
            return 2
        cloudserver.serve(
            listen=args.listen or "127.0.0.1:18080",
            upstream=args.upstream,
            api_key=args.api_key,
            auth=args.auth or "bearer",
            default_model=args.default_model or "",
            extra_headers=cloudgw.parse_extra_headers(args.header or []),
            verbose=args.verbose,
            model_map=cloudgw.parse_model_map(args.model_map or []),
            passthrough=args.passthrough,
        )
        return 0

    if what == "tls":
        if not args.cert or not args.key:
            ui.banner("TLS 终结器")
            ui.fail("需要 --cert 和 --key")
            ui.step("先生成证书：cdg serve cert --host 10.0.0.14 --out-dir .")
            return 2
        host, _, port = (args.listen or "0.0.0.0:8443").rpartition(":")
        tlsproxy.serve(
            host=host or "0.0.0.0",
            tls_port=int(port or 8443),
            upstream_port=args.upstream_port or 8686,
            cert=args.cert,
            key=args.key,
            verbose=args.verbose,
        )
        return 0

    if what == "forward":
        if not args.target:
            ui.banner("loopback 转发器")
            ui.fail("需要 --target，例如 10.0.0.14:8686")
            return 2
        host, _, port = (args.listen or "127.0.0.1:18080").rpartition(":")
        t_host, _, t_port = args.target.rpartition(":")
        forwarder.serve(host or "127.0.0.1", int(port or 18080),
                        t_host, int(t_port), args.verbose)
        return 0

    ui.fail(f"未知服务: {what}")
    return 2


def cmd_providers(_args) -> int:
    ui.banner("已知云端厂商", "预设 base URL / 协议 / 鉴权方式")
    rows = []
    for name, p in urlrules.list_providers():
        rows.append([
            S.white(name),
            p["base_url"],
            p["format"],
            p["auth"],
            S.gray(", ".join(p["models"][:2])),
        ])
    ui.table(rows, headers=["厂商", "base URL", "协议", "鉴权", "示例模型"])
    print()
    ui.step("cdg cloud --provider deepseek --api-key sk-xxx --list-models")
    print()
    return 0


# ---------------------------------------------------------------- 入口
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="cdg",
        description="把 Claude Desktop 指向你自己的模型服务（本地、局域网或云端）",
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
    p.add_argument("--prefer-1m", action="store_true",
                   help="加 modelPrefer1mContext：所有支持 1M 的模型都默认用 1M 窗口")
    p.add_argument("--developer-mode", action="store_true", help="加 developerModeEnabled（打开 Developer Mode）")
    p.add_argument("--deployment-3p", action="store_true",
                   help="加 deploymentMode=3p + disableDeploymentModeChooser（隐藏 claude.ai 登录入口）")
    p.add_argument("--egress-all", action="store_true",
                   help="加 coworkEgressAllowedHosts=[\\\"*\\\"]（工具可访问任意主机）")
    p.add_argument("--discovery", action="store_true",
                   help="开启模型自动发现（调用网关的 /v1/models）。"
                        "网关返回的是 Anthropic 认得的 Claude 模型名时才需要开")
    p.add_argument("--default-effort", choices=["low", "medium", "high", "xhigh", "max"],
                   help="默认模型的起始 effort")
    p.add_argument("--entry-id", help="指定条目 id（默认随机 uuid）")
    p.add_argument("--check", action="store_true", help="先探测再写")
    p.add_argument("--force", action="store_true", help="探测失败也照写")
    p.set_defaults(func=cmd_apply)

    p = sub.add_parser("cloud", help="接入云端 LLM（内置协议转换网关）")
    p.add_argument("--provider", help="厂商名，如 openai / deepseek / moonshot / qwen ...")
    p.add_argument("--upstream", help="上游 base URL（覆盖厂商预设）")
    p.add_argument("--api-key", default="", help="云端 API key")
    p.add_argument("--auth", choices=["bearer", "x-api-key"], help="鉴权方式")
    p.add_argument("--format", choices=["openai", "anthropic"], help="上游协议格式")
    p.add_argument("--listen", default="127.0.0.1:18080", help="本地转换网关监听地址")
    p.add_argument("--models", default="sonnet,opus,fable,haiku", help="Claude 侧模型别名")
    p.add_argument("--name", help="条目名称")
    p.add_argument("--prefer-1m", action="store_true")
    p.add_argument("--list-models", action="store_true", help="只列上游模型，不写配置")
    p.add_argument("--no-write", action="store_true", help="不写 Claude 配置")
    p.set_defaults(func=cmd_cloud)

    p = sub.add_parser("manage", help="打开图形化管理器（启停服务、开关机自启）")
    p.set_defaults(func=lambda a: __import__(
        "claude_desktop_gateway.svcmgr", fromlist=["gui"]).gui())

    p = sub.add_parser("providers", help="列出已知云端厂商")
    p.set_defaults(func=cmd_providers)

    p = sub.add_parser("serve", help="运行服务：云端网关 / TLS 终结器 / 转发器 / 生成证书")
    p.add_argument("what", choices=["cloud", "tls", "forward", "cert"])
    p.add_argument("--listen", help="监听地址，如 127.0.0.1:18080 / 0.0.0.0:8443")
    p.add_argument("--upstream", help="cloud: 上游 OpenAI 兼容地址")
    p.add_argument("--api-key", default="", help="cloud: 上游 API key")
    p.add_argument("--auth", choices=["bearer", "x-api-key"], help="cloud: 鉴权方式")
    p.add_argument("--default-model", help="cloud: 默认模型名")
    p.add_argument("--passthrough", action="store_true",
                   help="cloud: 上游本身就是 Anthropic Messages API 时用，"
                        "不做协议转换，只换模型名后原样转发")
    p.add_argument("--header", action="append", help="cloud: 额外请求头 'Name: value'")
    p.add_argument("--model-map", action="append", default=[],
                   help="cloud: 模型名映射 'claude-sonnet-5=真实模型名'，可重复")
    p.add_argument("--cert", help="tls: 证书 PEM")
    p.add_argument("--key", help="tls: 私钥 PEM")
    p.add_argument("--upstream-port", type=int, help="tls: 上游明文 HTTP 端口")
    p.add_argument("--target", help="forward: 上游 host:port")
    p.add_argument("--host", action="append", help="cert: IP 或域名，可重复")
    p.add_argument("--out-dir", help="cert: 输出目录")
    p.add_argument("--days", type=int, default=825, help="cert: 有效期天数")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("list", help="列出所有条目")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("switch", help="切换生效条目")
    p.add_argument("entry_id")
    p.set_defaults(func=cmd_switch)

    p = sub.add_parser("remove", help="删除一个条目（不能删生效中的）")
    p.add_argument("entry_id")
    p.add_argument("-y", "--yes", action="store_true", help="不询问")
    p.set_defaults(func=cmd_remove)

    p = sub.add_parser("prune", help="删除重复条目")
    p.add_argument("-y", "--yes", action="store_true", help="不询问")
    p.set_defaults(func=cmd_prune)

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
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print()
        ui.warn("已取消")
        return 130


if __name__ == "__main__":
    sys.exit(main())
