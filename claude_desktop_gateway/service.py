# -*- coding: utf-8 -*-
"""让网关持久：用【启动文件夹】自启（用户级，无需管理员权限）。"""
from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path


def _startup_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / \
               "Start Menu" / "Programs" / "Startup"
    return Path.home() / ".config" / "autostart"


def _bat_path(name: str) -> Path:
    return _startup_dir() / f"{name}.bat"


def install(name: str, exe: str, args: str) -> str:
    """写启动文件夹的 bat，并立即启动一次。"""
    try:
        d = _startup_dir()
        d.mkdir(parents=True, exist_ok=True)
        bat = _bat_path(name)
        bat.write_text(f'@echo off\nstart "" "{exe}" {args}\n', encoding="gbk")
        # 立即启动
        subprocess.Popen(f'"{exe}" {args}', shell=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "OK"
    except Exception as e:
        return str(e)


def start(name: str, exe: str, args: str) -> str:
    return install(name, exe, args)


def remove(name: str) -> str:
    try:
        p = _bat_path(name)
        if p.exists():
            p.unlink()
        return "OK"
    except Exception as e:
        return str(e)


def status(name: str) -> str:
    return "已安装" if _bat_path(name).exists() else "未安装"
