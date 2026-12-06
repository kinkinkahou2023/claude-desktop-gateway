"""终端 UI：颜色、盒子、表格、图标。

只依赖标准库。Windows 10+ 的终端支持 ANSI，`enable_windows_vt()` 负责打开。
没有颜色时全部降级为纯文本，不会花屏。
"""

from __future__ import annotations

import io
import os
import shutil
import sys
from typing import Iterable, Sequence


def _force_utf8() -> None:
    """把 stdout/stderr 强制成 UTF-8。

    PyInstaller 打包的 EXE 在中文 Windows 上默认是 GBK，
    输出 ✔ ✖ ▸ 这些字符会抛 UnicodeEncodeError 直接崩掉。
    """
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        enc = (getattr(stream, "encoding", "") or "").lower()
        if enc.startswith("utf"):
            continue
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                buf = getattr(stream, "buffer", None)
                if buf is not None:
                    setattr(sys, stream_name,
                            io.TextIOWrapper(buf, encoding="utf-8",
                                             errors="replace", line_buffering=True))
        except Exception:
            pass


_force_utf8()

# ---------------------------------------------------------------- 颜色
class _Style:
    """ANSI 转义序列。"""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        if not self.enabled or not text:
            return text
        return f"\033[{code}m{text}\033[0m"

    # 基础
    def bold(self, t: str) -> str:      return self._wrap("1", t)
    def dim(self, t: str) -> str:       return self._wrap("2", t)
    def italic(self, t: str) -> str:    return self._wrap("3", t)
    def under(self, t: str) -> str:     return self._wrap("4", t)
    def reverse(self, t: str) -> str:   return self._wrap("7", t)

    # 前景
    def red(self, t: str) -> str:       return self._wrap("38;5;203", t)
    def green(self, t: str) -> str:     return self._wrap("38;5;114", t)
    def yellow(self, t: str) -> str:    return self._wrap("38;5;179", t)
    def blue(self, t: str) -> str:      return self._wrap("38;5;75", t)
    def magenta(self, t: str) -> str:   return self._wrap("38;5;176", t)
    def cyan(self, t: str) -> str:      return self._wrap("38;5;80", t)
    def gray(self, t: str) -> str:      return self._wrap("38;5;245", t)
    def gray_d(self, t: str) -> str:    return self._wrap("38;5;240", t)
    def white(self, t: str) -> str:     return self._wrap("38;5;255", t)

    # 背景
    def bg_blue(self, t: str) -> str:    return self._wrap("48;5;24", t)
    def bg_green(self, t: str) -> str:   return self._wrap("48;5;28", t)
    def bg_red(self, t: str) -> str:     return self._wrap("48;5;52", t)
    def bg_gray(self, t: str) -> str:    return self._wrap("48;5;236", t)


def _detect_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    if os.environ.get("TERM") == "dumb":
        return False
    if sys.platform == "win32":
        return _enable_windows_vt()
    return sys.stdout.isatty()


def _enable_windows_vt() -> bool:
    """在 Windows 终端打开 ANSI 支持。"""
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
        handle = kernel32.GetStdHandle(-11)
        mode = wintypes.DWORD()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if mode.value & 0x0004:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


S = _Style(_detect_color())


def supports_unicode() -> bool:
    if os.environ.get("CDG_ASCII"):
        return False
    enc = (getattr(sys.stdout, "encoding", "") or "").lower()
    return "utf" in enc or "utf" in (os.environ.get("LANG", "") + os.environ.get("LC_ALL", "")).lower()


def _icon(uni: str, ascii_: str) -> str:
    """按终端能力选图标，避免 GBK 终端崩掉。"""
    return uni if supports_unicode() else ascii_


def term_width(default: int = 80) -> int:
    try:
        return shutil.get_terminal_size((default, 24)).columns
    except Exception:
        return default


# ---------------------------------------------------------------- 盒子
_UNI = {
    "tl": "╭", "tr": "╮", "bl": "╰", "br": "╯",
    "h": "─", "v": "│",
    "lt": "├", "rt": "┤",
}
_ASCII = {
    "tl": "+", "tr": "+", "bl": "+", "br": "+",
    "h": "-", "v": "|",
    "lt": "+", "rt": "+",
}


def _chars() -> dict[str, str]:
    return _UNI if supports_unicode() else _ASCII


def banner(title: str, subtitle: str = "") -> None:
    """顶部标题条。"""
    c = _chars()
    w = min(term_width(), 78)
    inner = w - 2

    print()
    print(S.cyan(c["tl"] + c["h"] * inner + c["tr"]))
    t = f" {title} "
    pad = inner - len(t)
    left = pad // 2
    line = " " * left + S.bold(S.white(title)) + " " * (pad - left)
    print(S.cyan(c["v"]) + line + S.cyan(c["v"]))
    if subtitle:
        st = f" {subtitle} "
        pad2 = inner - len(st)
        left2 = pad2 // 2
        line2 = " " * left2 + S.gray(st) + " " * (pad2 - left2)
        print(S.cyan(c["v"]) + line2 + S.cyan(c["v"]))
    print(S.cyan(c["bl"] + c["h"] * inner + c["br"]))


def section(title: str) -> None:
    """小节标题。"""
    c = _chars()
    print()
    print(f"{S.blue(c['h'] * 2)} {S.bold(S.blue(title))} {S.gray_d(c['h'] * 4)}")


def kv(key: str, value: str, key_width: int = 18, hint: str = "") -> None:
    """一行 key: value。"""
    pad = " " * max(0, key_width - len(key))
    line = f"  {S.gray(key)}{pad} {value}"
    if hint:
        line += f"  {S.gray_d(hint)}"
    print(line)


def ok(text: str) -> None:
    print(f"  {S.green(_icon('✔', 'OK'))} {text}")


def warn(text: str) -> None:
    print(f"  {S.yellow(_icon('!', '!'))} {text}")


def fail(text: str) -> None:
    print(f"  {S.red(_icon('✖', 'X'))} {text}")


def info(text: str) -> None:
    print(f"  {S.gray('·')} {text}")


def step(text: str) -> None:
    print(f"  {S.cyan(_icon('▸', '>'))} {text}")


def bullet(text: str) -> None:
    print(f"    {S.gray_d('·')} {text}")


def status_chip(text: str, ok_state: bool) -> str:
    """状态徽章。"""
    if ok_state:
        return S.green(S.bg_green(f" {text} "))
    return S.red(S.bg_red(f" {text} "))


def table(rows: Sequence[Sequence[str]], headers: Sequence[str] | None = None,
          indent: int = 2) -> None:
    """等宽表格。"""
    if not rows and not headers:
        return
    all_rows = ([list(headers)] if headers else []) + [list(r) for r in rows]
    widths = [max(len(str(r[i])) if i < len(r) else 0 for r in all_rows)
              for i in range(len(all_rows[0]))]

    pad = " " * indent
    if headers:
        cells = [S.gray_d(str(h).ljust(w)) for h, w in zip(headers, widths)]
        print(pad + "  ".join(cells).rstrip())
        print(pad + S.gray_d("  ".join("─" * w for w in widths)))
    for r in rows:
        cells = [str(c).ljust(w) if i < len(r) else " " * w
                 for i, (c, w) in enumerate(zip(r, widths))]
        print(pad + "  ".join(cells).rstrip())


def rule(width: int | None = None) -> None:
    c = _chars()
    w = width or min(term_width(), 78)
    print(S.gray_d(c["h"] * w))


def truncate(text: str, width: int) -> str:
    text = text or ""
    if len(text) <= width:
        return text
    if width <= 1:
        return text[:width]
    return text[: width - 1] + "…"


def masked(secret: str, keep: int = 4) -> str:
    """掩码显示密钥。"""
    if not secret:
        return S.gray_d("(未设置)")
    if secret.startswith("__sealed__"):
        return S.gray_d("(已由 Claude 用 DPAPI 加密)")
    if len(secret) <= keep * 2:
        return S.gray("•" * len(secret))
    return S.gray(secret[:keep] + "•" * 6 + secret[-keep:])


def progress_bar(done: int, total: int, width: int = 24) -> str:
    """进度条。"""
    if total <= 0:
        return ""
    ratio = max(0.0, min(1.0, done / total))
    filled = int(width * ratio)
    bar = "█" * filled + S.gray_d("░" * (width - filled))
    return f"{S.cyan(bar)} {ratio * 100:5.1f}%"


def wrap(text: str, width: int | None = None, indent: str = "    ") -> Iterable[str]:
    """按宽度折行。"""
    import textwrap
    w = width or min(term_width(), 78)
    for line in textwrap.wrap(text, w - len(indent)) or [""]:
        yield indent + line
