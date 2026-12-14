# ==========================================================
# 🚀 启动模型服务（llama serve，8080 端口，仅本机）
# 界面和公网链接在第 4 格，本格跑完自动进入第 4 格
# ==========================================================
import os, glob, time, shutil, urllib.request, subprocess

HOST = "127.0.0.1"
PORT = 8080
LOCAL_URL = "http" + "://" + HOST + f":{PORT}"
LOG_FILE = "/kaggle/working/llama_server.log"

subprocess.run("pkill -f 'llama serve' || true", shell=True)
subprocess.run("pkill -f 'cloudflared tunnel' || true", shell=True)
subprocess.run("pkill -f 'kaggle_ui_server' || true", shell=True)
time.sleep(2)

if AUTO_CLEAN_CACHE:
    cache_dir = os.path.expanduser("~/.cache/llama.cpp")
    if os.path.isdir(cache_dir):
        keep_keys = [SELECTED["hf"].split("/")[-1].split(":")[0].lower()]
        if SELECTED.get("hf_file"):
            keep_keys.append(SELECTED["hf_file"].lower())
        for p in glob.glob(os.path.join(cache_dir, "*")):
            if not any(k in os.path.basename(p).lower() for k in keep_keys):
                try:
                    if os.path.isdir(p): shutil.rmtree(p)
                    else: os.remove(p)
                except Exception: pass

cmd = [LLAMA_BIN, "serve", "-hf", SELECTED["hf"]]
if SELECTED.get("hf_file"):
    cmd += ["--hf-file", SELECTED["hf_file"]]
cmd += ["--host", HOST, "--port", str(PORT),
        "-ngl", "99", "-c", str(CTX_SIZE),
        "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]
print("正在下载并加载模型到双 T4 显存（首次下载约 2~3 分钟）...")
print("启动命令:", " ".join(cmd))
log_f = open(LOG_FILE, "w")
server_proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT)

ready, start_ts, last = False, time.time(), 0
while time.time() - start_ts < 900:
    if server_proc.poll() is not None:
        print("❌ 模型服务异常退出，最近日志如下：")
        with open(LOG_FILE, "r", errors="ignore") as f: print(f.read()[-3000:])
        raise RuntimeError("llama serve exited unexpectedly")
    try:
        with urllib.request.urlopen(f"{LOCAL_URL}/health", timeout=2) as resp:
            if resp.status == 200:
                ready = True; break
    except Exception: pass
    elapsed = int(time.time() - start_ts)
    if elapsed - last >= 20:
        last = elapsed
        print(f"⏳ 已等待 {elapsed}s，仍在下载/加载中...")
    time.sleep(2)

if not ready:
    raise TimeoutError("等待模型启动超时，请查看 /kaggle/working/llama_server.log")
print(f"🎉 {SELECTED['name']} 已加载就绪！（耗时 {int(time.time()-start_ts)}s）")
print("➡️ 继续运行第 4 格启动聊天界面...")
