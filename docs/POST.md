# 让 Claude Desktop 用上本地 Qwen：不破解、不绕签名

> 用的是 Anthropic 官方给企业用的 3P 网关功能。官方只给了 GUI，没给命令行，也没说配置文件在哪。

仓库：https://github.com/kinkinkahou2023/claude-desktop-gateway

---

## 起因

我有台机器跑着本地 Qwen（1M 上下文），平时用 Claude Desktop 干活——会话管理、Cowork、Code tab 都挺好用。但默认只能用 Anthropic 的模型。

搜了一圈，网上教的做法基本两类：改 `app.asar`，或者上中间代理做协议转换。前者要动程序文件，后者多一层转发、还会丢 prompt caching。

后来翻 `app.asar`（Electron 打包的明文 JS，**只是读，没改**）才发现：
**Claude Desktop 本来就支持接第三方网关**，官方文档在
[claude.com/docs/third-party/claude-desktop/gateway](https://claude.com/docs/third-party/claude-desktop/gateway)。

官方只给了两条路：GUI 里点（`Developer → Configure Third-Party Inference…`），或者用 MDM 批量推。**没有命令行。**

所以我写了个工具补上这块。

---

## 效果

模型选择器里显示 `Qwen3.6 1M`，实际推理跑在本地。

```
Claude Desktop ──HTTPS:8443──> TLS 终结器 ──> 模型服务 ──> Qwen3.6 (1M)
```

cc-switch 之类的工具完全不参与，客户端零中继，零协议转换。

---

## 三个不看源码猜不到的坑

### 1. 配置在 `configLibrary`，不是 `claude_desktop_config.json`

网上大部分教程让你改 `%APPDATA%\Claude\claude_desktop_config.json`。
**改了没用。** 当前版本读的是：

```
%LOCALAPPDATA%\Claude-3p\configLibrary\
├── _meta.json          {"entries": [...], "appliedId": "<uuid>"}
└── <uuid>.json         ← appliedId 指向的这个才生效
```

`Claude-Data\claude_pzs8sxrjxfjjc` 这种目录也是历史遗留，不读。

我是从进程命令行挖出来的：

```
claude.exe --type=renderer --user-data-dir="C:\Users\G\AppData\Local\Claude-3p"
```
