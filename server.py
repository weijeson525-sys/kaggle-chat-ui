import http.client, json, os, signal, subprocess, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
UPSTREAM = ("127.0.0.1", 8080)
CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models.json")
_lock = threading.Lock()
_state = {"state": "ready", "current": None, "target": None, "message": ""}
_last_activity = [time.time()]
def _touch(): _last_activity[0] = time.time()
def _cfg():
    try:
        with open(CFG_PATH) as f: return json.load(f)
    except Exception:
        return {"current": None, "llama_bin": "llama", "ctx": 32768, "models": {}}
def _health(timeout=2):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False
def _start_model(key):
    cfg = _cfg(); m = cfg["models"][key]
    subprocess.run("pkill -f 'llama serve' || true", shell=True)
    for _ in range(30):
        if not _health(1): break
        time.sleep(1)
    time.sleep(2)
    cmd = [cfg.get("llama_bin") or "llama", "serve", "-hf", m["hf"]]
    if m.get("hf_file"):
        cmd += ["--hf-file", m["hf_file"]]
    cmd += ["--host", "127.0.0.1", "--port", "8080", "-ngl", "99",
            "-c", str(cfg.get("ctx") or 32768), "-fa", "on",
            "-ctk", "q8_0", "-ctv", "q8_0"]
    log = open("/kaggle/working/llama_server.log", "ab")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    start = time.time()
    while time.time() - start < 900:
        if proc.poll() is not None:
            raise RuntimeError("llama serve exited, see llama_server.log")
        if _health():
            return
        time.sleep(2)
    raise TimeoutError("model load timeout 900s")
def _switch(key):
    prev = _state["current"] or _cfg().get("current")
    try:
        _start_model(key)
        with _lock:
            _state.update(state="ready", current=key, target=None,
                          message="切换完成")
    except Exception as e:
        msg = str(e)
        # 尽量恢复原模型
        try:
            if prev and prev != key:
                _start_model(prev)
                with _lock:
                    _state.update(state="error", current=prev, target=None,
                                  message=f"切换失败已恢复原模型: {msg}")
                return
        except Exception as e2:
            msg += f"; 恢复也失败: {e2}"
        with _lock:
            _state.update(state="error", current=prev, target=None, message=msg)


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
        if self.path.startswith("/v1/"): _touch()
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
    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send_html()
        elif self.path == "/api/model-status":
            cfg = _cfg()
            if _state["current"] is None: _state["current"] = cfg.get("current")
            self._json(200 if _state["state"] == "ready" else 503,
                       dict(_state, models={k: {"name": v.get("name", k),
                        "sampling": v.get("sampling") or {}}
                        for k, v in cfg.get("models", {}).items()}))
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
        if self.path == "/api/switch-model":
            length = int(self.headers.get("Content-Length") or 0)
            try: key = json.loads(self.rfile.read(length) or b"{}").get("key")
            except Exception: key = None
            cfg = _cfg()
            if key not in cfg.get("models", {}):
                self._json(400, {"ok": False, "error": f"unknown model {key}"}); return
            with _lock:
                if _state["state"] == "switching":
                    self._json(409, {"ok": False, "error": "正在切换中"}); return
                cur = _state["current"] or cfg.get("current")
                _state.update(state="switching", current=cur, target=key,
                              message="正在下载/加载模型…")
            _touch()
            threading.Thread(target=_switch, args=(key,), daemon=True).start()
            self._json(202, {"ok": True, "target": key}); return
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

def _idle_watch():
    limit = int(os.environ.get("IDLE_STOP_SEC", "1800"))
    while True:
        time.sleep(60)
        if os.environ.get("ALLOW_STOP") == "1" and limit > 0 and time.time() - _last_activity[0] > limit:
            print(f"idle {limit}s, auto stop session", flush=True)
            _stop_session()
            return

if __name__ == "__main__":
    threading.Thread(target=_idle_watch, daemon=True).start()
    port = int(os.environ.get("UI_PORT", "7860"))
    print(f"UI on http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
