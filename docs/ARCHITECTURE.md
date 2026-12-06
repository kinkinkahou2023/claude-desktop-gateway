# 架构

## 三条路

### A. HTTPS 直连（推荐）

```
Claude Desktop  ──HTTPS──>  TLS 终结器  ──HTTP──>  模型服务
(你的电脑)        8443      (模型服务器)          (同机 127.0.0.1:8686)
                           tlsproxy.py
```

**为什么需要**：Claude Desktop 的 schema 规定 `http://` 只能指向 loopback。
非 loopback 主机必须 `https://`。服务端加一层 TLS 是最干净的解法。

**它不是「路由」**：

- 不做协议转换（请求 / 响应 / SSE 全部原样透传）
- 不改模型名
- 不参与模型切换
- 相当于 `nginx` 在你应用前面的角色

```bash
# 服务端
python -m claude_desktop_gateway.mkcert --host 10.0.0.14 --out-dir /etc/cdg
python -m claude_desktop_gateway.tlsproxy \
    --cert /etc/cdg/server.pem --key /etc/cdg/server.key \
    --tls-port 8443 --upstream-port 8686

# 客户端（证书装进信任库）
cdg apply --url https://10.0.0.14:8443 --key your-key \
          --models 'claude-sonnet-5,1m,label=你的模型'
```

### B. 客户端 loopback 转发器

服务端只提供明文 HTTP 时用。转发器跑在**客户端**：

```
Claude Desktop  ──HTTP──>  转发器  ──TCP──>  模型服务
http://127.0.0.1:18080     (你的电脑)        http://host:8686
                           forwarder.py
```

```bash
python -m claude_desktop_gateway.forwarder --port 18080 --target 10.0.0.14:8686
cdg apply --url http://127.0.0.1:18080 --key your-key
```

纯 TCP 字节透传。

### C. 云端接入

云端说 OpenAI 协议，Claude Desktop 说 Anthropic 协议，中间需要翻译：

```
Claude Desktop  ──Anthropic──>  转换网关  ──OpenAI──>  云端 API
                              cloudserver.py
```

```bash
cdg cloud --provider deepseek --api-key sk-xxx
```

**注意**：这条路会丢掉 prompt caching，token 花费更高。

---

## 配置写到哪

```
<userData>/configLibrary/
├── _meta.json          {"entries": [...], "appliedId": "<uuid>"}
└── <uuid>.json         ← appliedId 指向的这个才生效
```

| 平台 | userData |
|---|---|
| Windows | `%LOCALAPPDATA%\Claude-3p` |
| macOS | `~/Library/Application Support/Claude-3p` |
| Linux | `~/.config/Claude-3p` |

**不是** `%APPDATA%\Claude`，也**不是** `Claude-Data\claude_pzs8sxrjxfjjc` —— 那两个都是历史遗留。
详见 [RESEARCH.md](RESEARCH.md)。
