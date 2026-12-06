"""loopback TCP 转发器：127.0.0.1:<local> -> <host>:<port>。

为什么需要它
------------
Claude Desktop 的 URL 校验只允许 http 指向 loopback 主机名
（127.0.0.1 / localhost / [::1]）。当模型服务在局域网另一台机器上、
且只提供明文 HTTP 时，可以在**客户端本机**跑一个转发器，
让 Claude 直连 http://127.0.0.1:<local>，由转发器再转发到真实地址。

和 cc-switch 的"路由模式"的区别
------------------------------
- cc-switch 路由：它自己占 15721，做 Anthropic->上游 的协议转换，还要改写模型名
- 本转发器：纯 TCP 字节透传，不解析不改写任何 HTTP 内容，不涉及模型名映射
  Claude 与模型服务之间仍然只有一跳（客户端 -> 服务端），
  转发器只是让地址落在 loopback 上。

用法
----
    python -m claude_desktop_gateway.forwarder --listen 18080 --target 10.0.0.14:8686
"""

from __future__ import annotations

import argparse
import socket
import socketserver
import sys
import threading
import time
from typing import Iterable


class _Pipe(socketserver.BaseRequestHandler):
    """把一个 socket 的内容原样搬到另一个 socket。"""

    def handle(self) -> None:
        upstream = self.server.upstream  # type: ignore[attr-defined]
        try:
            upstream.connect((self.server.target_host, self.server.target_port))  # type: ignore[attr-defined]
        except OSError as e:
            self.request.close()
            if self.server.verbose:  # type: ignore[attr-defined]
                print(f"[fwd] upstream connect failed: {e}", file=sys.stderr)
            return

        client = self.request
        client.settimeout(None)
        upstream.settimeout(None)
        lock = threading.Lock()
        total = [0, 0]  # up, down

        def pump(src: socket.socket, dst: socket.socket, idx: int) -> None:
            try:
                while True:
                    data = src.recv(65536)
                    if not data:
                        break
                    with lock:
                        total[idx] += len(data)
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                try:
                    dst.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        t1 = threading.Thread(target=pump, args=(client, upstream, 0), daemon=True)
        t2 = threading.Thread(target=pump, args=(upstream, client, 1), daemon=True)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        for s in (client, upstream):
            try:
                s.close()
            except OSError:
                pass
        if self.server.verbose:  # type: ignore[attr-defined]
            print(f"[fwd] closed up={total[0]}B down={total[1]}B", file=sys.stderr)


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    target_host = ""
    target_port = 0
    upstream: socket.socket
    verbose = False


def serve(listen_host: str, listen_port: int, target_host: str, target_port: int,
          verbose: bool = False) -> None:
    srv = _Server((listen_host, listen_port), _Pipe)
    srv.target_host = target_host
    srv.target_port = target_port
    srv.verbose = verbose
    srv.upstream = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    print(
        f"[fwd] http://{listen_host}:{listen_port} -> http://{target_host}:{target_port}",
        flush=True,
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="loopback TCP 转发器（让 Claude Desktop 能直连明文 HTTP 的局域网服务）")
    ap.add_argument("--listen", default="127.0.0.1", help="本地监听地址，默认 127.0.0.1")
    ap.add_argument("--port", type=int, default=18080, help="本地监听端口，默认 18080")
    ap.add_argument("--target", required=True, help="上游 host:port，例如 10.0.0.14:8686")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args(list(argv) if argv is not None else None)

    host, _, port = args.target.rpartition(":")
    if not host or not port.isdigit():
        ap.error("--target 必须是 host:port")
    serve(args.listen, args.port, host, int(port), args.verbose)
    return 0


if __name__ == "__main__":
    sys.exit(main())
