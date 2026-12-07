# claude-desktop-gateway

把 **Claude Desktop**（3P / third-party 部署模式）指向**你自己的**模型服务 —— 本机的、局域网的、远程的都行。

不是破解。Claude Desktop 官方就有这个功能，见
[Deploy Claude Desktop on 3P with an LLM gateway](https://claude.com/docs/third-party/claude-desktop/gateway)。
本项目做的是：**官方只给了 GUI 和 MDM，没给命令行、没开源、也没告诉你配置文件到底在哪**。这个工具补上这部分。

```
Claude Desktop  ──http(s)──>  你的网关 (Anthropic Messages API)  ──>  你的模型
```

---

## 它解决什么问题

你想用 Claude Desktop 这个**图形界面**（本地工具、Cowork、Code tab、会话管理都在），
但推理跑在自己机器上的本地模型（llama.cpp / vLLM / Ollama / PolyStrata / 任何兼容 Anthropic Messages API 的服务）。

官方支持这个，但有三个坑：

| 坑 | 官方文档 | 本工具怎么处理 |
|---|---|---|
| 配置文件到底在哪 | 只说"本地配置文件" | 自动定位（Windows/macOS/Linux 各不相同，且历史上换过名字） |
| `http://` 直连局域网 IP 会被判非法 | 没提 | `cdg check` 提前告诉你，并给出两条可行路径 |
| 只能点 GUI 改 | 是 | 命令行 + 脚本化，可批量部署 |

---

## 关键机制（实测得出，官方文档没写）

### 模型 ID 必须是「原生 Claude 模型 ID」

Claude Desktop 会校验 `inferenceModels` 里的模型名。写错就是这两种结局：

| 写法 | 结果 |
|---|---|
| `qwen3.6-35b` | 被移除 → `picker = 0`（模型选择器空的） |
| `anthropic/claude-sonnet-5` | `Configured model not available` |
| `claude-sonnet-5` | ✅ 正常 |

**只有 Claude 自己模型目录里存在的原生 ID 才被接受**。所以要用你的真实模型名（Qwen3.6、MiniMax-M3.1-Flash…）做显示名，而不是当 ID 用：

```json
{
  "name": "claude-sonnet-5",              ← 原生 ID，Claude 认得
  "labelOverride": "MiniMax-M3.1-Flash",  ← 显示名，随便填
  "supports1m": true,
  "prefer1m": true
}
```

### Effort（推理等级）自动跟着模型走

**不要写 `maxEffort`**。源码里它是 `.catch("low")` —— 不写等于锁死 low。
正确做法是用原生 ID，Claude 会去模型目录查这个模型自带的档位：

```
claude-sonnet-5-5   → low, medium, high, xhigh, max   (5档)
claude-opus-4-6     → low, medium, high, max           (4档)
claude-haiku-4-5-20251001 → []                          (无档位)
```

档位数量**每个模型不一样**，所以不能硬编码 —— 工具从
`<userData>/model-catalog/published.json` 动态读，官方改模型名会自动跟上。

### 模型名映射在网关层做

Claude 发的模型名（`claude-sonnet-5`）要变成上游认识的（`MiniMax-M3.1-Flash`），
这一步在本地网关做：

```
Claude Desktop ──Anthropic──> cdg 网关 ──换模型名──> 上游
                              (纯转发，不改协议)
```

### 和 CC Switch 的关系

CC Switch 也能做同样的事（它起一个本地代理 + 模型名映射）。区别：

| | CC Switch | 本工具 |
|---|---|---|
| 需要装 GUI 应用 | 要 | 免安装单文件 EXE |
| 命令行 / 脚本化 / 批量部署 | 无 | 有 |
| 写完配置后是否稳定 | **退出时会「写回直连」覆写配置** | 写一次就稳定 |
| 局域网自建模型的零中继直连 | 做不到（`http://` 非 loopback 会被拒） | 可以（服务端加 TLS 终结） |

两者可以共存：云端厂商用 CC Switch 切换方便，自建模型用本工具做零中继直连。

---

## 快速开始

```bash
pip install -e .

# 看看当前配置
cdg status

# 测一下网关通不通 + Claude 会不会接受这个 URL
cdg check --url https://10.0.0.14:8443 --key my-key

# 写入配置并启用
cdg apply \
    --url https://10.0.0.14:8443 \
    --key my-key \
    --models 'qwen3.6-35b,1m' \
    --prefer-1m

# 重启 Claude Desktop，完成
```

### 你的网关要实现什么

最小要求就一个 endpoint：

```
POST /v1/messages      # Anthropic Messages API，支持 streaming 和 tool use
```

可选：

```
GET  /v1/models        # 不实现的话，在配置里显式写 inferenceModels
```

> `inferenceGatewayBaseUrl` **不要带 `/v1`** —— Claude Desktop 自己会拼 `/v1/messages`。

---

## 关键点：为什么 `http://10.0.0.14:8686` 不行

Claude Desktop 的托管配置 schema（`app.asar` 内 `.vite/build/managedConfigSchemas.js`）里：

```js
var _m = new Set(["127.0.0.1","localhost","[::1]"]);

function K(e={}){ ...
    protocol === "https:"  -> 允许任意主机
    protocol === "http:"   -> 只在 allowHttp 或 (allowLoopbackHttp && 主机 ∈ _m) 时允许
}

var q = K({allowLoopbackHttp:!0});   // inferenceGatewayBaseUrl 用的就是这个
```

所以：

| URL | 结果 |
|---|---|
| `https://10.0.0.14:8443` | ✅ 任意主机都行 |
| `http://127.0.0.1:18080` | ✅ loopback 在白名单里 |
| `http://10.0.0.14:8686` | ❌ `must use https (or http on loopback)` |

这不是 bug，是防中间人攻击的安全策略。**本工具不会去改它**，而是给你两条官方允许的路：

### 方案 A：服务端加 TLS（真·直连，推荐）

在模型服务器上跑 TLS 终结器：

```bash
python -m claude_desktop_gateway.tlsproxy \
    --cert server.crt --key server.key \
    --tls-port 8443 --upstream-port 8686
```

客户端填 `https://10.0.0.14:8443`。请求原样转发、流式（SSE）原样透传，
Claude ↔ 模型之间**没有任何协议转换层**。

自签名证书需要客户端信任（客户端机器上，把证书放进"受信任的根证书颁发机构"）。

### 方案 B：客户端跑 loopback 转发器（最省事）

模型服务只提供明文 HTTP 时，在**客户端本机**跑：

```bash
python -m claude_desktop_gateway.forwarder --port 18080 --target 10.0.0.14:8686
```

然后 `cdg apply --url http://127.0.0.1:18080 --key my-key`。

转发器是**纯 TCP 字节透传**，不解析 HTTP、不改模型名、不做协议转换。

---

## 云端 LLM 接入

Claude Desktop 只说 Anthropic Messages API，而绝大多数云端服务说的是 OpenAI Chat Completions。
本工具内置一个协议转换网关，把两者接上：

```
Claude Desktop ──Anthropic──> 转换网关 ──OpenAI──> 云端 API
```

### 一条命令

```bash
cdg cloud --provider deepseek --api-key sk-xxx --list-models   # 先看看有哪些模型
cdg cloud --provider deepseek --api-key sk-xxx \
           --models 'claude-sonnet-5,1m;claude-haiku-4-5'       # 写配置
```

`cdg cloud` 会打印出启动转换网关的命令：

```bash
python -m claude_desktop_gateway.cloudserver \
    --upstream https://api.deepseek.com/v1 --api-key sk-xxx --listen 127.0.0.1:18080
```

### 内置厂商

| 厂商 | base URL | 协议 | 鉴权 |
|---|---|---|---|
| openai | `https://api.openai.com/v1` | openai | bearer |
| anthropic | `https://api.anthropic.com` | anthropic | x-api-key |
| deepseek | `https://api.deepseek.com/v1` | openai | bearer |
| moonshot | `https://api.moonshot.cn/v1` | openai | bearer |
| qwen | `https://dashscope.aliyuncs.com/compatible-mode/v1` | openai | bearer |
| siliconflow | `https://api.siliconflow.cn/v1` | openai | bearer |
| groq | `https://api.groq.com/openai/v1` | openai | bearer |
| together | `https://api.together.xyz/v1` | openai | bearer |
| ollama | `http://127.0.0.1:11434/v1` | openai | bearer |
| lmstudio | `http://127.0.0.1:1234/v1` | openai | bearer |

`cdg providers` 可以看完整列表。也可以用 `--upstream` 指定任意 OpenAI 兼容服务。

### 转换了什么

| Anthropic | OpenAI |
|---|---|
| `system`（数组/字符串） | 首条 `role: "system"` 消息 |
| `tools[].input_schema` | `tools[].function.parameters` |
| `tool_use` 内容块 | `tool_calls` |
| `tool_result` 内容块 | `role: "tool"` 消息 |
| 响应 `content` 块 | `choices[].message` |
| SSE 事件流 | `choices[].delta` → `content_block_delta` |

### 已知限制

* **Prompt caching 丢失**：Anthropic 的 `cache_control` 标记没法表达给 OpenAI 侧，
  会原样丢掉 —— 不会命中缓存，token 花费比直连 Claude API 高
* **Extended thinking 降级**：thinking 块会被当普通文本
* **图片降级**：`[image omitted]`
* **模型名要自己映射**：Claude 侧写 `claude-sonnet-5`，转换网关原样发给上游。
  上游不认这个名字时，用 `--default-model` 指定

---

## 1M 上下文

官方支持在 `inferenceModels` 条目上声明：

```json
{
  "inferenceModels": [
    { "name": "qwen3.6-35b", "supports1m": true, "prefer1m": true }
  ],
  "modelPrefer1mContext": true
}
```

命令行里直接写：

```bash
cdg apply --url https://... --key ... \
    --models 'qwen3.6-35b,1m' --prefer-1m
```

模型选项速查：

| 写法 | 含义 |
|---|---|
| `name` | 只有模型 ID |
| `name,1m` | `supports1m` + `prefer1m`（默认就用 1M 窗口） |
| `name,1m-extra` | 只 `supports1m`（多出一个带 1M 的条目，默认条目不变） |
| `name,as=claude-sonnet-5` | `behavesAs`：声明这个 ID 背后是哪个 Claude 模型 |
| `name,label=我的模型` | `labelOverride`：模型选择器里的显示名 |
| ~~`name,effort=xxx`~~ | ~~已废弃~~ `maxEffort` 不写等于锁死 low；档位应交给原生 Claude ID 自动决定 |

多个模型用 `;` 分隔。

---

## 命令

```
cdg status                     显示当前生效的网关配置
cdg apply    --url ... --key ...   写入并启用一个条目
cdg cloud    --provider ... --api-key ...   接入云端 LLM（带协议转换）
cdg providers                列出内置的云端厂商
cdg list                        列出所有条目
cdg switch  <entry-id>          切换生效条目
cdg check   --url ... --key ...  只探测，不改配置
cdg doctor                      全面诊断
```

### 多网关共存

`apply` 每次新建一个条目并把它设为生效，**不删旧条目**。想切回去：

```bash
cdg list
cdg switch 00000000-0000-4000-8000-000000157210
```

`apply` 之前会自动备份 `configLibrary/_meta.json` 和当前条目到 `configLibrary/.backups/`。

---

## 它到底改了哪些文件

**只有 Claude Desktop 自己的配置目录**，一处代码都没动：

```
%LOCALAPPDATA%\Claude-3p\configLibrary\_meta.json      <- 指向生效条目
%LOCALAPPDATA%\Claude-3p\configLibrary\<uuid>.json     <- 条目内容
```

macOS：`~/Library/Application Support/Claude-3p/configLibrary/`
Linux：`~/.config/Claude-3p/configLibrary/`

`CLAUDE_USER_DATA_DIR` 环境变量可以覆盖路径。

不修改 `app.asar`，不修改 `Claude.exe`，不碰签名，不动程序代码。

### 默认只写 6 个键（重要）

```json
{
  "inferenceProvider": "gateway",
  "inferenceGatewayBaseUrl": "https://10.0.0.14:8443",
  "inferenceGatewayAuthScheme": "bearer",
  "inferenceGatewayApiKey": "strata-local",
  "inferenceModels": ["claude-sonnet-5"],
  "modelDiscoveryEnabled": false
}
```

实测（Claude Desktop 18.35363.2.0）：**多写键会触发「Configuration may need attention」提示**。
本工具把其余键全部做成显式开关（`--deployment-3p` / `--egress-all` / `--prefer-1m` /
`--developer-mode` / `--default-effort`），保证默认路径一定是可用的。

看到那个提示时，用 `cdg apply` 重写一遍（默认最小集）就好。

### 模型名：想改显示名必须用 `anthropic/` 前缀

实测（Claude Desktop 18.35363.2.0）：

| 写法 | picker | 显示名 |
|---|---|---|
| `qwen3.6-35b` | **0（空）** | — |
| `claude-sonnet-5` | 1 | `Sonnet 5`（`label=` 被忽略） |
| `anthropic/claude-sonnet-5` + `label=Qwen3.6 1M` | 1 | **`Qwen3.6 1M`** ✅ |

gateway 模式下模型 ID 必须能映射到 Anthropic 模型，源码里的校验报错原文：

```
expected a gateway model route referencing an Anthropic model
(e.g. claude-sonnet-4-5, anthropic/claude-*)
```

所以推荐：

```bash
cdg apply --url https://10.0.0.14:8443 --key your-key \
    --models 'anthropic/claude-sonnet-5,1m,label=Qwen3.6 1M'
```

网关收到什么 model 名无所谓 —— 绝大多数网关（llama.cpp / vLLM / Strata / Ollama）
忽略这个字段，按自己实际加载的模型回答。

---

## 排查

```bash
cdg doctor
```

会检查：user-data 目录、configLibrary、生效条目、URL 是否合法、网关端口是否可达。

常见症状：

| 现象 | 原因 |
|---|---|
| `Your provider setup needs a fix` | URL 没通过 schema 校验（比如 `http://` 指向非 loopback），看 `cdg check` 的解释 |
| `Can't reach <addr>` | 网关没起，或者填了 `/v1` 后缀（不要带） |
| 模型选择器是空的 | 网关没实现 `GET /v1/models`，在 `--models` 里显式写模型 |
| 工具调用失败 | 网关没实现 Anthropic 的 tool use 格式 |

---

## 合规说明

本项目使用的全部能力都是 Anthropic 官方文档里写明的：

- [Deploy Claude Desktop on 3P with an LLM gateway](https://claude.com/docs/third-party/claude-desktop/gateway)
- [Configuration reference](https://claude.com/docs/third-party/claude-desktop/configuration)
- [Models and effort levels](https://claude.com/docs/third-party/claude-desktop/models)

本项目**不**修改 Claude 的程序代码、不绕过任何签名或完整性校验、不绕过付费墙。
它只是把 GUI 里能填的配置用命令行写进 Claude 自己的配置文件。

Anthropic 的服务条款仍然适用于你使用 Claude Desktop 本身；
把第三方模型接入 GUI 属于官方支持的 3P 部署场景，但**商用分发**请自行确认合规。
本项目作者与 Anthropic 无关联。

---

## License

MIT
