"""HTTPS -> HTTP 反向终结器（跑在模型服务器上）。

用途
----
Claude Desktop 只允许 http 指向 loopback 主机名。要让客户端**真正直连**
局域网地址上的明文 HTTP 模型服务，服务端这边加一层 TLS 终结即可：
Claude 连 https://10.0.0.14:8443 -> 终结器 -> http://127.0.0.1:8686。

这样客户端与模型服务之间**没有中间协议转换层**，请求原样转发，
流式（SSE）也原样透传。

证书
----
自签名即可（本工具会生成并打印安装指引）。客户端机器需要把该证书
加入「受信任的根证书颁发机构」，否则 Electron 会报证书错误。

用法
----
    python -m claude_desktop_gateway.tlsproxy \\
        --cert server.crt --key server.key --tls-port 8443 --upstream-port 8686
"""

from __future__ import annotations

import argparse
import http.server
import socketserver
import ssl
import sys
import urllib.error
import urllib.request
from typing import Iterable

#: hop-by-hop 头，不转发（由底层库重新生成）
HOP_BY_HOP = frozenset({
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
})


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    upstream_port = 8686
    verbose = False

    def log_message(self, fmt: str, *args) -> None:
        if self.verbose:
            sys.stderr.write("[tls] " + (fmt % args) + "\n")

    def _proxy(self, method: str) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        body = self.rfile.read(length) if length > 0 else None

        url = f"http://127.0.0.1:{self.upstream_port}{self.path}"
        headers = {
            k: v for k, v in self.headers.items()
            if k.lower() not in HOP_BY_HOP
        }
        headers.setdefault("anthropic-version", "2023-06-01")

        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            resp = urllib.request.urlopen(req, timeout=600)
        except urllib.error.HTTPError as e:
            resp = e
        except Exception as e:  # noqa: BLE001
            payload = (
                '{"type":"error","error":{"type":"api_error","message":'
                f'"upstream unreachable: {e}"}}}}'
            ).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        self.send_response(resp.status)
        ctype = resp.headers.get("Content-Type")
        if ctype:
            self.send_header("Content-Type", ctype)

        # 流式响应：逐块透传（chunked）
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while True:
                chunk = resp.read(4096)
                if not chunk:
                    break
                self.wfile.write(b"%X\r\n" % len(chunk) + chunk + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            resp.close()

    def do_GET(self) -> None:
        self._proxy("GET")

    def do_POST(self) -> None:
        self._proxy("POST")

    def do_DELETE(self) -> None:
        self._proxy("DELETE")

    def do_PUT(self) -> None:
        self._proxy("PUT")


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(host: str, tls_port: int, upstream_port: int, cert: str, key: str,
          verbose: bool = False) -> None:
    _Handler.upstream_port = upstream_port
    _Handler.verbose = verbose

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)

    httpd = _Server((host, tls_port), _Handler)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
    print(f"[tls] https://{host}:{tls_port} -> http://127.0.0.1:{upstream_port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="HTTPS -> HTTP 反向终结器")
    ap.add_argument("--cert", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--tls-port", type=int, default=8443)
    ap.add_argument("--upstream-port", type=int, default=8686)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(list(argv) if argv is not None else None)
    serve(args.host, args.tls_port, args.upstream_port, args.cert, args.key, args.verbose)
    return 0


if __name__ == "__main__":
    sys.exit(main())
