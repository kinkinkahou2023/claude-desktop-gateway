"""打包入口：双击走 GUI，带参数走 CLI。"""
import sys


def main():
    if len(sys.argv) == 1:
        from claude_desktop_gateway.gui import main as gui_main
        gui_main()
    else:
        from claude_desktop_gateway.cli import main as cli_main
        sys.exit(cli_main())


if __name__ == "__main__":
    main()
