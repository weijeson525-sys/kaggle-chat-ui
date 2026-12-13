# ==========================================================
# 💬 Claude 风格聊天界面 + 公网链接（保持本格运行）
# 界面文件在 github.com/weijeson525-sys/kaggle-chat-ui
# 打开打印出的链接即可对话；用完点界面里的「停止 Session」
# ==========================================================
import json, os, re, subprocess, threading, time, urllib.request

UI_DIR = "/kaggle/working/kaggle_ui"
os.makedirs(UI_DIR, exist_ok=True)
try: os.remove("/kaggle/working/STOP_SESSION")
except Exception: pass
RAW = "https://raw.githubusercontent.com/weijeson525-sys/kaggle-chat-ui/main/"
for name, dest in [("index.html", "index.html"), ("server.py", "kaggle_ui_server.py")]:
    urllib.request.urlretrieve(RAW + name, os.path.join(UI_DIR, dest))
print("✅ 界面文件已拉取")
# 模型切换配置：界面下拉切换时后端按此重启 llama serve；已下载模型走 llama.cpp 缓存不重复下载
with open(os.path.join(UI_DIR, "models.json"), "w") as f:
    json.dump({"current": MODEL, "llama_bin": LLAMA_BIN, "ctx": CTX_SIZE,
               "models": MODELS}, f, ensure_ascii=False)

subprocess.run("pkill -f 'kaggle_ui_server' || true", shell=True)
subprocess.run("pkill -f 'cloudflared tunnel' || true", shell=True)
time.sleep(1)
env = dict(os.environ, UI_PORT="7860", ALLOW_STOP="1")
ui_proc = subprocess.Popen(
    ["python3", os.path.join(UI_DIR, "kaggle_ui_server.py")],
    stdout=open("/kaggle/working/ui_server.log", "w"),
    stderr=subprocess.STDOUT, env=env)
for _ in range(30):
    try:
        with urllib.request.urlopen("http://127.0.0.1:7860/", timeout=2) as r:
            if r.status == 200: break
    except Exception: time.sleep(1)
else:
    raise RuntimeError("界面服务启动失败，看 /kaggle/working/ui_server.log")
print("✅ 聊天界面已启动，正在建立公网通道...")

# 固定链接：Notebook Secrets 里有 CF_TUNNEL_TOKEN 就用命名隧道，否则临时链接
cf_token = None
try:
    from kaggle_secrets import UserSecretsClient
    cf_token = UserSecretsClient().get_secret("CF_TUNNEL_TOKEN")
except Exception:
    pass
if cf_token:
    cf_cmd = [CF_BIN, "tunnel", "--no-autoupdate", "run", "--token", cf_token]
    print("💬 聊天界面地址: https://kaggle.jesonwei.us.ci", flush=True)
else:
    cf_cmd = [CF_BIN, "tunnel", "--url", "http://127.0.0.1:7860"]
cf_proc = subprocess.Popen(cf_cmd, stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT, text=True, bufsize=1)

def _watch_cf():
    printed = False
    for line in cf_proc.stdout:
        m = re.search(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", line)
        if m and not printed:
            printed = True
            print("=" * 60, flush=True)
            print(f"💬 聊天界面地址: {m.group(0)}", flush=True)
            print(f"🔌 OpenAI API 地址: {m.group(0)}/v1", flush=True)
            print(f"🤖 当前运行模型: {SELECTED['hf']}", flush=True)
            print("=" * 60, flush=True)
            print("提示：保持本格运行即可持续对话；用完点界面里的「停止 Session」。", flush=True)
threading.Thread(target=_watch_cf, daemon=True).start()
try:
    while not os.path.exists("/kaggle/working/STOP_SESSION"):
        time.sleep(2)
    print("🛑 收到界面停止请求，本格正常退出（Save & Run All 模式下容器随之回收、停止计费）。", flush=True)
except KeyboardInterrupt:
    print("\n正在关闭界面与隧道...")
finally:
    cf_proc.terminate(); ui_proc.terminate()
