"""让 `python -m claude_desktop_gateway` 可用。"""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
