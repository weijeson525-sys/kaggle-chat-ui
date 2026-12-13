import http.client, os, signal, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
UPSTREAM = ("127.0.0.1", 8080)

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a):
        pass
    def _send_html(self):
        with open(HTML_PATH, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def _proxy(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        conn = http.client.HTTPConnection(*UPSTREAM, timeout=600)
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in ("host", "content-length", "connection")}
        try:
            conn.request(method, self.path, body=body, headers=headers)
            resp = conn.getresponse()
        except Exception as e:
            msg = ('{"error":"upstream not ready: %s"}' % e).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)
            return
        self.send_response(resp.status)
        for k, v in resp.getheaders():
            if k.lower() not in ("content-length", "transfer-encoding", "connection"):
                self.send_header(k, v)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while True:
                chunk = resp.read1(8192)
                if not chunk:
                    break
                self.wfile.write(b"%X\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            conn.close()
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send_html()
        else:
            self._proxy("GET")
    def do_POST(self):
        if self.path == "/api/stop-session":
            body = b'{"ok":true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
            if os.environ.get("ALLOW_STOP") == "1":
                threading.Thread(target=_stop_session, daemon=True).start()
            return
        self._proxy("POST")

def _stop_session():
    time.sleep(1)
    subprocess.run("pkill -f 'llama serve' || true", shell=True)
    subprocess.run("pkill -f 'cloudflared tunnel' || true", shell=True)
    time.sleep(1)
    # 写 flag 通知第 4 格正常退出；Save & Run All 模式下 cell 结束即回收容器停计费
    try:
        open("/kaggle/working/STOP_SESSION", "w").write("stop")
    except Exception:
        pass
    time.sleep(2)
    os._exit(0)

if __name__ == "__main__":
    port = int(os.environ.get("UI_PORT", "7860"))
    print(f"UI on http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
