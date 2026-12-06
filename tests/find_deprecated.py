"""二分定位：哪个配置字段触发 Claude Desktop 的「Configuration may need attention」提示。

做法：逐个删除字段 -> 重启 Claude -> 读 main.log 里是否有对应的 warn -> 复现。

用法：python tests/find_deprecated.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from claude_desktop_gateway import configlib, paths  # noqa: E402

LOG = Path(os.environ["LOCALAPPDATA"]) / "Claude-3p" / "logs" / "main.log"


def read_cfg() -> dict:
    e = configlib.applied_entry()
    return dict(e.config) if e else {}


def write_cfg(cfg: dict) -> None:
    e = configlib.applied_entry()
    e.config = cfg
    e.save()


def log_mtime() -> float:
    try:
        return LOG.stat().st_mtime
    except OSError:
        return 0.0


def tail_log() -> str:
    try:
        with LOG.open("r", encoding="utf-8", errors="replace") as f:
            return f.read()[-20000:]
    except OSError:
        return ""


def restart_claude(wait: int = 45) -> str:
    subprocess.run(["taskkill", "/F", "/IM", "claude.exe"],
                   capture_output=True, text=True)
    time.sleep(6)
    subprocess.run(["cmd", "/c", "start", "shell:AppsFolder\\Claude_pzs8sxrjxfjjc!Claude"],
                   capture_output=True, text=True)
    time.sleep(wait)
    return tail_log()


def main() -> int:
    original = read_cfg()
    print("当前字段:", ", ".join(sorted(original)))
    print()

    results: list[tuple[str, str]] = []
    for key in list(original.keys()):
        if key in ("inferenceProvider", "inferenceGatewayBaseUrl"):
            continue  # 删了就没法连了，跳过
        cfg = dict(original)
        cfg.pop(key, None)
        write_cfg(cfg)
        print(f"测试: 去掉 {key} ...", flush=True)
        out = restart_claude()
        hits = [ln for ln in out.splitlines()
                if "deprecat" in ln.lower() or "may need attention" in ln.lower()
                or "ConfigHealth" in ln]
        verdict = "有提示" if any("deprecat" in h.lower() for h in hits) else "无提示"
        results.append((key, verdict))
        print(f"  -> {verdict}")
        for h in hits[-4:]:
            print("     ", h[:180])

    write_cfg(original)
    print()
    print("=== 结果 ===")
    for k, v in results:
        print(f"  {k:<32} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
