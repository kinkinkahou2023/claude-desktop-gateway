"""客户端 loopback 转发器：127.0.0.1:<port> -> <host>:<port>。

解决的核心问题
--------------
Claude Desktop 只允许 http:// 指向 loopback（127.0.0.1/localhost/[::1]）。
别人的本地 LLM 通常只提供 http://10.0.0.14:8686 这种明文 HTTP，
服务端不会帮你做 TLS。

解法全在**客户端**：跑这个转发器，Claude 连 http://127.0.0.1:18080
（命中白名单），转发器把字节原样转发到远端的明文 HTTP 服务。

- 零服务端改动
- 零证书
- 纯 TCP 字节透传，不改 HTTP、不改模型名、无协议转换

用法：
    python -m claude_desktop_gateway.forwarder --port 18080 --target 10.0.0.14:8686
"""
from __future__ import annotations
import argparse
import socket
import socketserver
import sys
import threading

TARGET_HOST = ""
TARGET_PORT = 0
VERBOSE = False


class _Pipe(socketserver.BaseRequestHandler):
    def handle(self):
        # 每个连接独立建 upstream，避免并发串流
        try:
            up = socket.create_connection((TARGET_HOST, TARGET_PORT), timeout=10)
        except OSError as e:
            if VERBOSE:
                print(f"[fwd] upstream connect failed: {e}", file=sys.stderr)
            return
        client = self.request
        with up:
            # 双向必须并发：HTTP 客户端发完请求后不会关闭连接，
            # 它在等响应。串行转发会导致 up->client 永远不执行（死锁）。
            t1 = threading.Thread(target=self._copy, args=(client, up))
            t2 = threading.Thread(target=self._copy, args=(up, client))
            t1.start()
            t2.start()
            t1.join()
            t2.join()

    @staticmethod
    def _copy(src, dst):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(listen_host="127.0.0.1", listen_port=18080,
          target_host="", target_port=0, verbose=False):
    global TARGET_HOST, TARGET_PORT, VERBOSE
    TARGET_HOST, TARGET_PORT, VERBOSE = target_host, target_port, verbose
    srv = _Server((listen_host, listen_port), _Pipe)
    print(f"[fwd] http://{listen_host}:{listen_port} -> http://{target_host}:{target_port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="客户端 loopback 转发器")
    ap.add_argument("--listen", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--target", required=True, help="上游 host:port")
    a = ap.parse_args(list(argv) if argv is not None else None)
    host, _, port = a.target.rpartition(":")
    if not host or not port.isdigit():
        ap.error("--target 必须是 host:port")
    serve(a.listen, a.port, host, int(port), verbose=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
