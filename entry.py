"""打包入口：双击打开图形界面，带参数走命令行。

启动异常会写到 %LOCALAPPDATA%\ClaudeDesktopGateway\startup.log，
方便排查（GUI 模式下 stderr 看不到）。
"""
import sys
import traceback


def _log_exc():
    try:
        import os
        from pathlib import Path
        d = Path(os.environ.get("LOCALAPPDATA", ".")) / "ClaudeDesktopGateway"
        d.mkdir(parents=True, exist_ok=True)
        (d / "startup.log").write_text(
            traceback.format_exc(), encoding="utf-8")
    except Exception:
        pass


def main():
    try:
        if len(sys.argv) == 1:
            from claude_desktop_gateway.svcmgr_ui import gui
            return gui()
        from claude_desktop_gateway.cli import main as cli_main
        return cli_main()
    except SystemExit:
        raise
    except Exception:
        _log_exc()
        raise


if __name__ == "__main__":
    sys.exit(main())
