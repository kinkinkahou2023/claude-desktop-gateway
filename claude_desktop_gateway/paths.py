"""定位 Claude Desktop 的 user-data 目录与 configLibrary。

这些路径是逆向 Claude Desktop 的 app.asar 得到的，不是猜的：

index.pre.js:
    var Za = "-3p", Qa = "Claude", $a = "AnthropicClaude", eo = `${Qa}${Za}`;
    function io() {
      if (process.env.CLAUDE_USER_DATA_DIR) return app.getPath("userData");
      if (process.platform === "win32" && process.env.LOCALAPPDATA)
        return path.join(process.env.LOCALAPPDATA, eo);
      let e = app.getPath("userData");
      return e.endsWith(Za) ? e : `${e}${Za}`;
    }
    function lo() {   // 旧版迁移源
      if (process.platform !== "win32" || !process.env.APPDATA) return null;
      return path.join(process.env.APPDATA, eo);
    }
    function _o() { return path.join(io(), "configLibrary"); }
    function yo() { return path.join(_o(), "_meta.json"); }
    function vo(id) { return path.join(_o(), `${id}.json`); }

同时 claude.exe 的子进程命令行里直接写着：
    --user-data-dir=C:\\Users\\G\\AppData\\Local\\Claude-3p
"""

from __future__ import annotations

import os
import platform
from pathlib import Path

#: Claude 用来给 3p（third-party）部署模式加的后缀
SUFFIX = "-3p"


def user_data_dir() -> Path:
    """Claude Desktop 当前的 user-data 目录。"""
    override = os.environ.get("CLAUDE_USER_DATA_DIR")
    if override:
        return Path(override)

    if platform.system() == "Windows":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / f"Claude{SUFFIX}"

    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / f"Claude{SUFFIX}"

    return Path.home() / ".config" / f"Claude{SUFFIX}"


def legacy_user_data_dirs() -> list[Path]:
    """历史上用过的目录，Claude 启动时会从这里迁移。"""
    out: list[Path] = []
    if platform.system() == "Windows":
        roaming = os.environ.get("APPDATA")
        if roaming:
            out.append(Path(roaming) / f"Claude{SUFFIX}")
            out.append(Path(roaming) / "Claude")
        # 商店版（MSIX）包内目录
        local = os.environ.get("LOCALAPPDATA")
        if local:
            packages = Path(local) / "Packages"
            if packages.is_dir():
                for pkg in packages.glob("Claude_*"):
                    out.append(pkg / "LocalCache" / "Local" / f"Claude{SUFFIX}")
    return [p for p in out if p.exists()]


def config_library_dir() -> Path:
    """configLibrary 目录，里面放每个配置条目的 json。"""
    return user_data_dir() / "configLibrary"


def meta_path() -> Path:
    """configLibrary/_meta.json —— 指明当前生效的是哪个条目。"""
    return config_library_dir() / "_meta.json"


def entry_path(entry_id: str) -> Path:
    """某个条目的 json 路径。"""
    return config_library_dir() / f"{entry_id}.json"


def user_config_path() -> Path:
    """<userData>/claude_desktop_config.json —— 用户级配置，优先级低于 configLibrary。"""
    return user_data_dir() / "claude_desktop_config.json"


def find_installed_claude() -> Path | None:
    """尽力找到 Claude.exe / Claude.app，仅用于提示信息。"""
    system = platform.system()
    if system == "Windows":
        local = os.environ.get("LOCALAPPDATA")
        winget = os.environ.get("LOCALAPPDATA")
        candidates: list[Path] = []
        if winget:
            candidates.append(
                Path(winget) / "Microsoft" / "WindowsApps"
            )
        for base in candidates:
            if not base.is_dir():
                continue
            for pkg in base.glob("Claude_*"):
                exe = pkg / "app" / "Claude.exe"
                if exe.exists():
                    return exe
    elif system == "Darwin":
        app = Path("/Applications/Claude.app")
        if app.exists():
            return app
    return None
