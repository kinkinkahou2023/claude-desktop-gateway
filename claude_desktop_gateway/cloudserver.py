"""云端接入网关的 HTTP 服务端。

    Claude Desktop ──Anthropic Messages API──> 本服务 ──OpenAI──> 云端

对外只暴露 Anthropic 协议（Claude Desktop 只认这个），
对内翻译成上游的 OpenAI 协议。
"""

from __future__ import annotations

import argparse
import http.server
import json
import socketserver
import sys
import urllib.error
import urllib.request
from typing import Any, Iterator

from . import cloudgw, ui
from .ui import S


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    upstream = ""
    api_key = ""
    auth = "bearer"
    default_model = ""
    extra_headers: dict[str, str] = {}
    verbose = False
    model_map: dict = {}
    passthrough = False

    def log_message(self, fmt: str, *args) -> None:
        if self.verbose:
            sys.stderr.write("[cloudgw] " + (fmt % args) + "\n")

    # ---------------------------------------------------------- 工具
    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    # ---------------------------------------------------------- 路由
    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/")
        if path in ("/v1/models", "/models"):
            self._json(200, {"object": "list", "data": [
                {"id": self.default_model or "model", "object": "model",
                 "type": "model", "display_name": self.default_model or "model"}
            ]})
        elif path in ("/health", "/"):
            self._json(200, {"status": "ok", "upstream": self.upstream})
        else:
            self._json(404, {"type": "error", "error": {
                "type": "not_found", "message": f"no route for {path}"}})

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/")
        if path in ("/v1/messages", "/messages"):
            self._handle_messages()
        elif path in ("/v1/chat/completions", "/chat/completions"):
            self._handle_passthrough()
        else:
            self._json(404, {"type": "error", "error": {
                "type": "not_found", "message": f"no route for {path}"}})

    # ---------------------------------------------------------- 处理
    def _handle_passthrough(self) -> None:
        """OpenAI -> OpenAI：原样转发（方便本地 OpenAI 客户端也用这个端口）。"""
        body = self._read_body()
        url = self.upstream.rstrip("/") + "/chat/completions"
        req = urllib.request.Request(
            url, data=json.dumps(body).encode(),
            headers=cloudgw.upstream_headers(self.api_key, self.auth, self.extra_headers),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            self._json(e.code, {"error": {"message": e.read().decode("utf-8", "replace")[:400]}})
            return
        except Exception as e:  # noqa: BLE001
            self._json(502, {"type": "error", "error": {
                "type": "api_error", "message": str(e)}})
            return
        self._json(200, data)

    def _relay(self, req):
        """原样转发请求并把响应送回客户端（支持 SSE 流式）。"""
        try:
            resp = urllib.request.urlopen(req, timeout=600)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            self._json(e.code, {"type": "error", "error": {
                "type": "api_error", "message": detail[:800]}})
            return
        except Exception as e:  # noqa: BLE001
            self._json(502, {"type": "error", "error": {
                "type": "api_error", "message": f"upstream unreachable: {e}"}})
            return

        ctype = resp.headers.get("Content-Type") or ""
        if "text/event-stream" in ctype:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                while True:
                    chunk = resp.read(4096)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                resp.close()
            return

        body = resp.read()
        resp.close()
        self.send_response(resp.status)
        self.send_header("Content-Type", ctype or "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle_messages(self) -> None:
        body = self._read_body()

        if self.passthrough:
            if self.verbose:
                import sys as _sys
                keys = [k for k in body.keys() if k not in ("messages", "system", "tools")]
                _sys.stderr.write("[gw] keys=%s effort=%r output_config=%r thinking=%r\n"
                                 % (keys, body.get("effort"),
                                    body.get("output_config"), body.get("thinking")))
                _sys.stderr.flush()
            # 上游本身就是 Anthropic Messages API（如 MiniMax 的 /anthropic/v1），
            # 不需要协议转换，只换模型名后原样转发。
            req_model = body.get("model") or ""
            candidates = [req_model]
            if req_model.startswith("anthropic/"):
                candidates.append(req_model[len("anthropic/"):])
            else:
                candidates.append("anthropic/" + req_model)
            mapped = ""
            for c in candidates:
                if c in self.model_map:
                    mapped = self.model_map[c]
                    break
            if not mapped and "*" in self.model_map:
                mapped = self.model_map["*"]
            if mapped:
                body = dict(body)
                body["model"] = mapped
            url = self.upstream.rstrip("/") + "/messages"
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers=cloudgw.upstream_headers(self.api_key, self.auth, self.extra_headers),
                method="POST",
            )
            self._relay(req)
            return

        oai = cloudgw.anthropic_to_openai(body, self.default_model)
        req_model = oai.get("model") or ""
        candidates = [req_model]
        if req_model.startswith("anthropic/"):
            candidates.append(req_model[len("anthropic/"):])
        else:
            candidates.append("anthropic/" + req_model)
        for c in candidates:
            if c in self.model_map:
                oai["model"] = self.model_map[c]
                break
        else:
            if self.default_model:
                oai["model"] = self.default_model
        url = self.upstream.rstrip("/") + "/chat/completions"
        req = urllib.request.Request(
            url, data=json.dumps(oai).encode(),
            headers=cloudgw.upstream_headers(self.api_key, self.auth, self.extra_headers),
            method="POST",
        )

        try:
            resp = urllib.request.urlopen(req, timeout=600)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            self._json(e.code, {"type": "error", "error": {
                "type": "api_error", "message": detail[:800]}})
            return
        except Exception as e:  # noqa: BLE001
            self._json(502, {"type": "error", "error": {
                "type": "api_error", "message": f"upstream unreachable: {e}"}})
            return

        if oai.get("stream"):
            self._stream(resp, oai.get("model", self.default_model))
        else:
            try:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            except Exception as e:  # noqa: BLE001
                self._json(502, {"type": "error", "error": {
                    "type": "api_error", "message": f"bad upstream body: {e}"}})
                return
            resp.close()
            self._json(200, cloudgw.openai_to_anthropic(data, oai.get("model", "")))

    def _stream(self, resp, model: str) -> None:
        """流式：OpenAI SSE -> Anthropic SSE。"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for chunk in cloudgw.convert_stream(resp, model):
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            resp.close()


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(listen: str, upstream: str, api_key: str, auth: str,
          default_model: str, extra_headers: dict[str, str],
          verbose: bool = False, model_map=None, passthrough: bool = False) -> None:
    host, _, port = listen.rpartition(":")
    host = host or "127.0.0.1"

    _Handler.upstream = upstream
    _Handler.api_key = api_key
    _Handler.auth = auth
    _Handler.default_model = default_model
    _Handler.extra_headers = extra_headers
    _Handler.verbose = verbose
    _Handler.passthrough = passthrough
    _Handler.model_map = model_map or {}

    httpd = _Server((host, int(port)), _Handler)

    ui.banner("云端 LLM 接入网关", "Anthropic ↔ OpenAI 协议转换")
    ui.section("监听")
    ui.kv("本地地址", S.cyan(f"http://{host}:{port}"))
    ui.kv("路由", "/v1/messages  (Anthropic)   /v1/chat/completions  (OpenAI 直通)")
    ui.section("上游")
    ui.kv("地址", S.cyan(upstream))
    ui.kv("鉴权", f"{auth}  {ui.masked(api_key)}")
    ui.kv("默认模型", default_model or "(由请求指定)")
    if extra_headers:
        ui.kv("额外请求头", ", ".join(extra_headers.keys()))
    ui.rule()
    print()
    ui.step("在 Claude Desktop 里填这个地址（key 随便填，本地不校验）：")
    print()
    print(f"      {S.white(f'cdg apply --url http://{host}:{port} --key local')}")
    print()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main(argv: list[str] | None = None) -> int:
    ap = cloudgw.build_parser()
    args = ap.parse_args(list(argv) if argv is not None else None)
    serve(
        args.listen,
        args.upstream,
        args.api_key,
        args.auth,
        args.default_model,
        cloudgw.parse_extra_headers(args.header),
        verbose=False,
        model_map=cloudgw.parse_model_map(args.model_map),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
