"""Claude Desktop Gateway — 把 Claude Desktop 指向你自己的本地 / 局域网模型服务。

关键事实（全部逆向自 Claude Desktop 的 app.asar，见 docs/RESEARCH.md）：

1. 真实 user-data 目录
   - Windows: %LOCALAPPDATA%\\Claude-3p
   - macOS:   ~/Library/Application Support/Claude-3p
   - Linux:   ~/.config/Claude-3p
   - 覆盖:    环境变量 CLAUDE_USER_DATA_DIR
   （商店版/安装版路径不同；Claude-Data\\claude_pzs8sxrjxfjjc 这类目录是历史遗留，不是当前读取路径）

2. 真正生效的配置在 <userData>\\configLibrary\\
   - _meta.json          -> {"entries":[{"id":..,"name":..}], "appliedId":"<uuid>"}
   - <appliedId>.json    -> 该条目的实际配置
   Claude 只读 appliedId 指向的那个条目。

3. URL 校验规则（managedConfigSchemas.js 里的 K()）
   https: 任意主机均可
   http:  仅限 127.0.0.1 / localhost / [::1]
   -> 所以 http://10.0.0.14:8686 会被判 "malformed"，
      要直连局域网 IP，服务端必须提供 HTTPS。
"""

from .version import __version__

__all__ = ["__version__"]
