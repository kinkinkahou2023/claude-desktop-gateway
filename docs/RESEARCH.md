# 研究笔记：Claude Desktop 3P 网关配置的内部机制

本文件记录这个工具用到的**全部**逆向结论，以及每个结论的证据来源。
所有内容都来自**读取** Claude Desktop 安装目录里的 `app.asar`（Electron 打包格式，
内容是明文 JavaScript），**没有修改任何程序代码**。

分析对象：Claude Desktop for Windows，Store 版 `18.35363.2.0_x64__pzs8sxrjxfjjc`
（`C:\Program Files\WindowsApps\Claude_18.35363.2.0_x64__pzs8sxrjxfjjc\`）。

> `app.asar` 的 SHA-256：`7A0C69B5F22E9CD689C980BC5DC2B236D73F89F403EE68530074B90B46803748`
> （112 MB，2113 个条目）。分析结束后原文件未变。

---

## 1. user-data 目录在哪

**结论**：Windows 上是 `%LOCALAPPDATA%\Claude-3p`。

**证据 A —— 进程命令行**（最直接）：

```
claude.exe --type=renderer --user-data-dir="C:\Users\G\AppData\Local\Claude-3p" ...
```

**证据 B —— `index.pre.js`**：

```js
var Za = "-3p", Qa = "Claude", $a = "AnthropicClaude", eo = `${Qa}${Za}`;
function io() {
  if (process.env.CLAUDE_USER_DATA_DIR) return app.getPath("userData");
  if (process.platform === "win32" && process.env.LOCALAPPDATA)
    return path.join(process.env.LOCALAPPDATA, eo);      // -> %LOCALAPPDATA%\Claude-3p
  let e = app.getPath("userData");
  return e.endsWith(Za) ? e : `${e}${Za}`;
}
function lo() {                                              // 旧版迁移源
  if (process.platform !== "win32" || !process.env.APPDATA) return null;
  return path.join(process.env.APPDATA, eo);                // -> %APPDATA%\Claude-3p
}
```

**证据 C —— `index.chunk-DY4kCHeu.js`**（同一套逻辑的另一个 chunk）：

```js
var zi = "-3p", Bi = "Claude", lSe = `${Bi}${zi}`;
function Vi() {
  if (process.env.CLAUDE_USER_DATA_DIR) return app.getPath("userData");
  if (process.platform === "win32" && process.env.LOCALAPPDATA)
    return path.join(process.env.LOCALAPPDATA, lSe);
  ...
}
```

### 常见误区

| 目录 | 是什么 |
|---|---|
| `%APPDATA%\Claude` | 非 3p 版本的路径，3p 模式下**不读** |
| `%LOCALAPPDATA%\Claude-Data\claude_pzs8sxrjxfjjc` | 早期/其它版本的遗留目录，**当前版本不读** |
| `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Local\Claude-3p` | MSIX 包内路径 |

> 实际排障时最容易被这三个目录坑住：往里面写配置，Claude 一点反应都没有。

---

## 2. 真正生效的配置在 configLibrary

**结论**：不是 `claude_desktop_config.json`，而是
`%LOCALAPPDATA%\Claude-3p\configLibrary\<uuid>.json`，由 `_meta.json` 的
`appliedId` 指定哪个条目生效。

**证据 —— `index.pre.js`**：

```js
function _o() { return path.join(io(), "configLibrary"); }
function vo(e) { return path.join(_o(), `${e}.json`); }
function yo() { return path.join(_o(), "_meta.json"); }
```

**证据 —— `index.chunk-B5CXEJcI.js`**（读取逻辑）：

```js
let s = await V(path.join(e, "configLibrary", "_meta.json"));
...
let l = s?.appliedId;
if (!c && typeof l === "string" && /^[a-f0-9-]{36}$/.test(l)) {
  let t = await V(path.join(e, "configLibrary", `${l}.json`));
  ...
}
```

**实际文件内容**（本机当时的样子）：

`configLibrary/_meta.json`
```json
{
  "entries": [ { "id": "00000000-0000-4000-8000-000000157210", "name": "CC Switch" } ],
  "appliedId": "00000000-0000-4000-8000-000000157210"
}
```

`configLibrary/00000000-0000-4000-8000-000000157210.json`
```json
{
  "coworkEgressAllowedHosts": ["*"],
  "disableDeploymentModeChooser": true,
  "inferenceGatewayApiKey": "__sealed__:v1:...",
  "inferenceGatewayAuthScheme": "bearer",
  "inferenceGatewayBaseUrl": "http://127.0.0.1:15721/claude-desktop",
  "inferenceProvider": "gateway",
  "inferenceModels": ["claude-sonnet-5", "claude-opus-5", "claude-fable-5", "claude-haiku-4-5"],
  "modelDiscoveryEnabled": true
}
```

注意 `inferenceGatewayApiKey` 是 `__sealed__:v1:...` 形式 —— Claude 用 Windows
DPAPI 加密后存回。**明文写进去也能用**，Claude 启动时会自己重新密封。

---

## 3. URL 校验规则

**结论**：`http:` 只放行 loopback 主机名；`https:` 放行任意主机。

**证据 —— `.vite/build/managedConfigSchemas.js`**：

```js
var _m = new Set(["127.0.0.1","localhost","[::1]"]);

function ym(e) {                                   // 广义 loopback 判定
  let t = vm(e.toLowerCase());
  if (t === "localhost" || t.endsWith(".localhost")) return true;
  let n = /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/.exec(t);
  if (n) return n[1] === "127" || n[1] === "0";
  if (t.startsWith("[") && t.endsWith("]")) {
    let e = t.slice(1,-1);
    if (e === "::1" || e === "::") return true;
    ...
  }
  return false;
}

function K(e = {}) {
  return P(
    k((t) => {                                     // 归一化：没协议头就补 https://
      if (typeof t !== "string") return t;
      let n = t.trim();
      return n && !e.allowHttp && !/^[a-z][a-z0-9+.-]*:\/\//i.test(n) ? `https://${n}` : n;
    }),
    bp(S().trim().url().refine((t) => {
      try {
        let { protocol: n, hostname: r } = new URL(t);
        return n === "https:"
          ? (!e.rejectLoopback || !ym(r))
          : n === "http:" && (!!e.allowHttp || !!(e.allowLoopbackHttp && _m.has(r)));
      } catch { return false; }
    }, { message: ... }))
  );
}

var q = K({ allowLoopbackHttp: true });            // inferenceGatewayBaseUrl 用这个
```

`inferenceGatewayBaseUrl` 的字段定义：

```js
xy = E({ provider: O("gateway"),
         baseUrl: F(P(q.optional(), { redact: "hostname" }),
                    { flatKey: "inferenceGatewayBaseUrl", ... }) })
```

**所有 `K()` 变体**（共 13 处调用）：

| 变体 | 用途 |
|---|---|
| `K({allowLoopbackHttp:true})` | `inferenceGatewayBaseUrl` 等 |
| `K({allowLoopbackHttp:true,rejectQueryAndFragment:true})` | 某些 URL |
| `K({rejectLoopback:true})` | 明确禁止 loopback 的字段 |
| `K({allowHttp:true})` | `egressProxyUrl`、`egressProxyPacUrl` |

**注意**：`http:` 分支用的是 `_m.has(r)` —— **精确匹配集合**，不是 `ym()` 那个
广义判定。所以 `http://127.0.0.1.nip.io` 会被拒。

### 实测记录

| 写入的 URL | 结果 |
|---|---|
| `http://10.0.0.14:8686` | 界面报 `Your provider setup needs a fix`（malformed） |
| `http://127.0.0.1:18080` | 正常，Claude 连上了 |

---

## 4. 3P 部署模式

**结论**：客户端支持并已在使用 3P 模式，`deploymentMode` / `disableDeploymentModeChooser`
是官方配置键。

**证据 —— 进程命令行里的 `--desktop-managed-config`**：

```json
{
  "deploymentMode": "3p",
  "userPluginMarketplacesEnabled": true,
  "userPluginUploadsEnabled": true,
  "deploymentOrganizationUuid": "3f3b6a86-...",
  ...
}
```

**证据 —— asar 里的官方文档基址**：

```js
U = "https://claude.com/docs/third-party/claude-desktop"
```

并有多个 `docsUrl: `${U}/gateway#...`` 引用。

对应官方文档页：
- [Deploy Claude Desktop on 3P with an LLM gateway](https://claude.com/docs/third-party/claude-desktop/gateway)
- [Configuration reference](https://claude.com/docs/third-party/claude-desktop/configuration)
- [Models and effort levels](https://claude.com/docs/third-party/claude-desktop/models)

---

## 5. 网关的协议要求

官方文档说得很清楚，本工具的 `probe()` 按此实现：

- `POST /v1/messages` —— Anthropic Messages API，**必须支持 streaming 和 tool use**
- `GET /v1/models` —— 可选；不实现就在配置里显式写 `inferenceModels`
- `inferenceGatewayBaseUrl` **不带 `/v1`**，app 自己拼 `/v1/messages`
- 网关应原样透传 `usage`（含 `cache_read_input_tokens`）和错误状态码，
  否则会话压缩逻辑会出问题

---

## 6. 1M 上下文

官方支持在 `inferenceModels` 条目上声明：

| 字段 | 作用 |
|---|---|
| `supports1m: true` | 多出一个带 **1M** 的条目 |
| `prefer1m: true` | 只显示一个条目，新会话直接用 1M 窗口 |
| `behavesAs` | 声明这个 ID 背后是哪个 Claude 模型（决定 Effort 控件和窗口大小） |
| `labelOverride` | 模型选择器里的显示名 |
| `maxEffort` | 该模型允许的最高 effort |

全局开关：`modelPrefer1mContext: true`（对所有 `supports1m` 的模型生效）。

> 用网关上非 Anthropic 模型时，Claude Desktop **默认认为上下文是 200K**。
> 想要 1M，必须显式声明 `supports1m` / `prefer1m` / `behavesAs`。
> 这也是本工具 `--models 'xxx,1m'` 和 `--prefer-1m` 的由来。

---

## 7. Developer Mode

配置键名是 **`developerModeEnabled`**，不是 `developerMode`。

**证据 —— asar**：

```js
developerModeEnabled: F(w().optional(), { flatKey: "developerModeEnabled", ... }),
// 以及 feature flag：
isLocalDevMcpEnabled: KT("local_mcp"),
developerModeEnabled: KT("developer_mode"),
keepAwakeEnabled: KT(...)
```

---

## 8. cc-switch 之类的工具是怎么做的

CC Switch 在 `~/.cc-switch/cc-switch.db`（SQLite）里存 provider，
`app_type = 'claude-desktop'`。它的 `providers.meta` 决定是直连还是代理：

```json
{ "claudeDesktopMode": "proxy", "claudeDesktopModelRoutes": { ... }, "apiFormat": "anthropic" }
```

`"proxy"` 模式下它会：
1. 起一个本地 HTTP 代理（默认 `127.0.0.1:15721`）
2. 在 `configLibrary` 写一个条目，`inferenceGatewayBaseUrl` 指向
   `http://127.0.0.1:15721/claude-desktop`
3. 做 Anthropic → 上游 的协议转换和模型名映射

日志里的关键行：

```
[MODE] claude-desktop enter：直连 → 路由，路由 <provider>，客户端配置已重写
[MODE] claude-desktop exit：路由 → 直连，客户端配置写回直连供应商 <provider>
写回直连的 Claude Desktop 配置失败，改为官方: 该供应商是 Claude Desktop 本地路由模式，
    不能按直连模式写入 (This Claude Desktop provider uses proxy mode and cannot be written as direct mode)
```

**本项目与 CC Switch 的区别**：

| | CC Switch | 本项目 |
|---|---|---|
| 协议转换 | 做（改模型名、转换格式） | 不做 |
| 本地代理 | 起（占一个端口） | 不起（方案 A）或纯 TCP 透传（方案 B） |
| 目标 | 切换多家云厂商 | 直连你自己的模型服务 |

---

## 9. 怎么读 app.asar（无 npm 依赖）

asar 格式 = 一个 Chromium Pickle 头的 JSON + 拼接的文件内容。
头部解析：

```js
const pickle2Size = buf.readUInt32LE(4);   // 第二段 pickle 的总长
const strLen      = buf.readUInt32LE(12);  // JSON 字符串长度
const header      = JSON.parse(buf.slice(16, 16 + strLen));
const dataOffset  = 8 + pickle2Size;       // 文件内容起点
```

文件条目形如：

```json
{ "files": { "path": { "size": 12345, "offset": "0" } } }
```

本仓库早期用过一个自带的 `asar-tool.js`（见 git 历史），后来不再需要，
因为结论已经固化到 `claude_desktop_gateway/` 里。

---

## 10. CC Switch 是怎么做的（逆向自 cc-switch.exe）

从二进制里挖出的字符串（`cc_switch_lib::claude_desktop_config` 模块）：

```
inferenceProvider  inferenceGatewayBaseUrl  inferenceModels
modelDiscoveryEnabled  claude_desktop.provider.official_not_routable
apply  configLibrary/...json  _meta.json  claude_desktop_config.json
sonnet  opus  fable  haiku  /claude-desktop
claude-sonnet-5   ANTHROPIC_DEFAULT_SONNET_MODEL
claude-opus-5     ANTHROPIC_DEFAULT_OPUS_MODEL
claude-haiku-4-5  ANTHROPIC_DEFAULT_HAIKU_MODEL
claude-fable-5    ANTHROPIC_DEFAULT_FABLE_MODEL
claude-haiku-5-5
supported installed configured profilePath configLibraryPath mode
expectedBaseUrl actualBaseUrl proxyRunning staleRawModels missingRouteMappings
```

### 架构

```
Claude Desktop ──http://127.0.0.1:15721/claude-desktop──> cc-switch 代理
                     ├─ 多协议转换（Anthropic / OpenAI Responses / OpenAI Chat）
                     ├─ 模型名映射（claude-sonnet-5 → MiniMax-M3.1-Flash）
                     └─ 转发到上游
```

代理路径带 `/claude-desktop` 后缀，用来区分 Claude Desktop 的请求和其他客户端。

### 关键：它写进 configLibrary 的是原生 Claude 模型 ID

```
claude-sonnet-5   claude-opus-5   claude-haiku-4-5   claude-fable-5
```

**这印证了本工具的核心结论**：模型 ID 必须是 Claude 自己目录里存在的原生 ID。
用 `anthropic/claude-sonnet-5` 或 `qwen3.6-35b` 都会被拒。

### 它硬编码了每档位的多个候选 ID

```
opus:   claude-opus-5      / claude-opus-5-5
sonnet: claude-sonnet-5    / claude-sonnet-5-5
fable:  claude-fable-5     / claude-fable-5-2 / claude-fable-5-1
haiku:  claude-haiku-5-5
```

官方改模型名时它必须跟着更新（`claude-haiku-4-5` 就因此失效过）。

**本工具的做法更好**：从 Claude 自己的模型目录
（`<userData>/model-catalog/published.json`）实时读，官方改名自动跟上；
同时保留历史候选作为兜底（见 `catalog.py` 的 `FALLBACK_CANDIDATES`）。

### 它的"路由"到底是什么

不是路由分发，是**本地 SSL/协议转发 + 模型名映射**。
本工具的网关做的是同一件事，只是协议转换更少（Anthropic 直通）。

差别在配置生命周期：
- CC Switch 退出时会「写回直连」覆写用户配置（日志：`退出清理完成：客户端已指回直连`）
- 本工具写一次就稳定

---

## 11. 附：asar 里的其它有用信息

**Electron fuse**（`Claude.exe` 里查）：

```
EnableEmbeddedAsarIntegrityValidation  = False
OnlyLoadAppFromAsar                    = True
```

即该构建**没有**开启 asar 完整性校验（我们也没去改它 —— 我们根本没改 asar）。

**HTTP/2 与协议**：Claude Desktop 的 gateway 模式只用 HTTP/1.1 + SSE，
所以自建的终结器只要支持 chunked 透传就能工作。
