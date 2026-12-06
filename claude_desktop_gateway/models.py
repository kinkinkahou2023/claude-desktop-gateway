"""inferenceModels 条目的解析与构造。

官方文档：https://claude.com/docs/third-party/claude-desktop/models.md

每个条目可以是：
  * 一个模型 ID 字符串，或
  * 一个对象，对象里 `name` 是模型 ID，其余字段可选：
      labelOverride  显示名（给路由别名用）
      supports1m     true -> 额外多出一个带 **1M** 的条目，1M 上下文
      prefer1m       true（需配合 supports1m）-> 只显示一个条目，新会话直接用 1M
      behavesAs      这个 ID 背后其实是哪个 Claude 模型（给别名用，决定
                      Effort 控件和上下文窗口大小）
      maxEffort      该模型允许的最高 effort（low/medium/high/xhigh/max）

命令行里用紧凑写法描述一个模型：

    qwen3.6-35b                      -> {"name": "qwen3.6-35b"}
    qwen3.6-35b,1m                   -> {"name": ..., "supports1m": true, "prefer1m": true}
    qwen3.6-35b,1m,as=claude-sonnet-5 -> 再加 behavesAs
    qwen3.6-35b,label=Qwen3.6 1M     -> labelOverride
    qwen3.6-35b,effort=max           -> maxEffort

多个模型用 ';' 分隔（逗号已被单个模型的选项占用）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

VALID_EFFORTS = ("low", "medium", "high", "xhigh", "max")


@dataclass
class ModelSpec:
    """一个 inferenceModels 条目。"""

    name: str
    label_override: str | None = None
    supports_1m: bool = False
    prefer_1m: bool = False
    behaves_as: str | None = None
    max_effort: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_config(self) -> dict[str, Any]:
        """转成 Claude 认识的条目对象；没有任何可选字段时返回字符串。"""
        cfg: dict[str, Any] = {"name": self.name}
        if self.label_override:
            cfg["labelOverride"] = self.label_override
        if self.supports_1m:
            cfg["supports1m"] = True
        if self.prefer_1m and self.supports_1m:
            cfg["prefer1m"] = True
        if self.behaves_as:
            cfg["behavesAs"] = self.behaves_as
        if self.max_effort:
            cfg["maxEffort"] = self.max_effort
        cfg.update(self.extra)
        if len(cfg) == 1:
            return self.name  # 只有 name 时用字符串形式更简洁
        return cfg


class ModelSpecError(ValueError):
    pass


def parse_one(spec: str) -> ModelSpec:
    """解析单个模型描述。"""
    parts = [p.strip() for p in spec.split(",")]
    name = parts[0]
    if not name:
        raise ModelSpecError(f"模型描述缺少名字: {spec!r}")

    m = ModelSpec(name=name)
    for opt in parts[1:]:
        if not opt:
            continue
        if opt == "1m":
            m.supports_1m = True
            m.prefer_1m = True
        elif opt == "1m-extra":
            # 只多出一个 1M 条目，不替换默认条目
            m.supports_1m = True
        elif opt.startswith("as="):
            m.behaves_as = opt[3:].strip()
            if not m.behaves_as:
                raise ModelSpecError(f"as= 需要一个模型 ID: {spec!r}")
        elif opt.startswith("label="):
            m.label_override = opt[6:].strip()
        elif opt.startswith("effort="):
            e = opt[len("effort="):].strip().lower()
            if e not in VALID_EFFORTS:
                raise ModelSpecError(
                    f"effort 只能是 {'/'.join(VALID_EFFORTS)}: {spec!r}"
                )
            m.max_effort = e
        else:
            raise ModelSpecError(
                f"无法识别的选项 {opt!r}（可用：1m, 1m-extra, as=, label=, effort=）"
            )
    return m


def parse(specs: str) -> list[dict[str, Any] | str]:
    """解析整串模型列表。多个模型用 ';' 分隔。"""
    out: list[dict[str, Any] | str] = []
    for chunk in specs.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        out.append(parse_one(chunk).to_config())
    if not out:
        raise ModelSpecError("至少要指定一个模型")
    return out


def parse_cli_args(items: list[str]) -> list[dict[str, Any] | str]:
    """从命令行 --model 重复选项解析。"""
    out: list[dict[str, Any] | str] = []
    for item in items:
        out.append(parse_one(item).to_config())
    if not out:
        raise ModelSpecError("至少要指定一个模型")
    return out
