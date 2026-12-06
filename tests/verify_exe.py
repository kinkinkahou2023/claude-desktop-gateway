"""EXE 端到端验收：假上游 + cdg serve cloud + 真实请求。"""
import json, subprocess, threading, time, urllib.request, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

EXE = "dist/cdg.exe"
UP, GW = 18991, 18992
seen = []

class Up(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else {}
        seen.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        out = {"id":"x","model":body.get("model","m"),"choices":[{
            "message":{"role":"assistant","content":"你好，世界"},
            "finish_reason":"stop"}],
            "usage":{"prompt_tokens":9,"completion_tokens":3}}
        self.wfile.write(json.dumps(out, ensure_ascii=False).encode())

threading.Thread(target=lambda: HTTPServer(("127.0.0.1", UP), Up).serve_forever(), daemon=True).start()
time.sleep(1)

p = subprocess.Popen([EXE,"serve","cloud","--upstream",f"http://127.0.0.1:{UP}/v1",
                      "--api-key","test","--listen",f"127.0.0.1:{GW}"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(4)

req = urllib.request.Request(
    f"http://127.0.0.1:{GW}/v1/messages",
    data=json.dumps({"model":"claude-sonnet-5","max_tokens":20,
                     "messages":[{"role":"user","content":"hi"}]}).encode(),
    headers={"Content-Type":"application/json","x-api-key":"k"})
try:
    res = json.loads(urllib.request.urlopen(req, timeout=15).read())
    text = "".join(c.get("text","") for c in res.get("content",[]) if c.get("type")=="text")
    print("响应文本:", text)
    print("stop_reason:", res.get("stop_reason"))
    print("usage:", res.get("usage"))
    print("上游收到 model:", seen[0].get("model") if seen else "无")
    ok = text == "你好，世界" and res.get("stop_reason")=="end_turn" and seen
    print("结果:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)
except Exception as e:
    print("失败:", type(e).__name__, e)
    sys.exit(1)
finally:
    p.terminate()
