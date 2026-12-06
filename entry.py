"""PyInstaller 打包入口。

双击运行时（没有参数）会显示欢迎界面并等待按键，不会一闪而过。
命令行带参数时正常执行。
"""

import sys


def _interactive_welcome():
    """无参数双击时的欢迎界面。"""
    try:
        from claude_desktop_gateway import ui
        from claude_desktop_gateway.ui import S
        from claude_desktop_gateway.version import __version__

        ui.banner("Claude Desktop Gateway", f"v{__version__}")
        print()
        print(f"  {S.green('这是命令行工具，请在终端里运行：')}")
        print()
        print(f"      {S.white('cdg status')}      查看当前配置")
        print(f"      {S.white('cdg doctor')}      全链路体检")
        print(f"      {S.white('cdg --help')}      查看所有命令")
        print()
        print(f"  {S.gray('用法：打开 PowerShell / CMD，把 cdg.exe 拖进去回车')}")
        print()
        print(f"      {S.gray('例：C:\\> cdg.exe doctor')}")
        print()
        print(f"  {S.yellow('详细说明: https://github.com/kinkinkahou2023/claude-desktop-gateway')}")
        print()
        try:
            input(f"  {S.gray('按回车键退出...')}")
        except EOFError:
            pass
    except Exception:
        # 兜底：就算 UI 模块出问题也不闪退
        print("Claude Desktop Gateway - 命令行工具")
        print("请在终端运行 cdg.exe --help 查看用法")
        print("https://github.com/kinkinkahou2023/claude-desktop-gateway")
        try:
            input("按回车键退出...")
        except EOFError:
            pass


if __name__ == "__main__":
    if len(sys.argv) == 1:
        _interactive_welcome()
    else:
        from claude_desktop_gateway.cli import main
        sys.exit(main())
