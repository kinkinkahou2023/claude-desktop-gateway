"""PyInstaller 打包入口。

直接调用 cli.main()，避免 `python -m` 的 runpy 开销。
"""

import sys

from claude_desktop_gateway.cli import main

if __name__ == "__main__":
    sys.exit(main())
