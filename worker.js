// Kaggle 一键开机门卫 Worker
// 路由: kaggle.jesonwei.us.ci/* (外层已有 Cloudflare Access owner-only)
// 隧道后端: kaggle-origin.jesonwei.us.ci (Access + Service Token, 仅本 Worker 可达)
// Secrets: KAGGLE_API_TOKEN, CF_ACCESS_CLIENT_ID, CF_ACCESS_CLIENT_SECRET
const OWNER = "Weijeson525@gmail.com";
const ORIGIN = "https://kaggle-origin.jesonwei.us.ci";
const KAGGLE_USER = "jeson2026wei";
const KAGGLE_SLUG = "kaggle-multi-llm-hub";
const KAGGLE_API = "https://api.kaggle.com/v1/kernels.KernelsApiService";

let readyCacheUntil = 0;

function originHeaders(env, extra = {}) {
  return {
    "CF-Access-Client-Id": env.CF_ACCESS_CLIENT_ID,
    "CF-Access-Client-Secret": env.CF_ACCESS_CLIENT_SECRET,
    ...extra,
  };
}

async function probeOrigin(env) {
  if (Date.now() < readyCacheUntil) return true;
  try {
    const r = await fetch(ORIGIN + "/api/model-status", {
      headers: originHeaders(env),
      signal: AbortSignal.timeout(4000),
    });
    if (r.ok) {
      const st = await r.json().catch(() => ({}));
      if (st.state === "ready") { readyCacheUntil = Date.now() + 10000; return true; }
    }
  } catch (e) {}
  return false;
}

async function kaggle(env, method, body) {
  const r = await fetch(`${KAGGLE_API}/${method}`, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${env.KAGGLE_API_TOKEN}`,
      "Content-Type": "application/json",
      "User-Agent": "kaggle-boot-worker/1.0",
    },
    body: JSON.stringify(body),
  });
  const text = await r.text();
  let data = {};
  try { data = JSON.parse(text); } catch (e) {}
  if (!r.ok) throw new Error(`Kaggle ${method} HTTP ${r.status}: ${text.slice(0, 300)}`);
  return data;
}

async function kernelStatus(env) {
  const d = await kaggle(env, "GetKernelSessionStatus", {
    userName: KAGGLE_USER, kernelSlug: KAGGLE_SLUG,
  });
  // proto JSON 省略默认值: QUEUED=0 时 status 字段缺失
  if (d.status === undefined || d.status === null) return "QUEUED";
  const names = ["QUEUED","RUNNING","COMPLETE","ERROR","CANCEL_REQUESTED","CANCEL_ACKNOWLEDGED","NEW_SCRIPT"];
  if (typeof d.status === "number") return names[d.status] || "UNKNOWN";
  return d.status.toString().toUpperCase();
}

async function boot(env) {
  const cur = await kernelStatus(env).catch(() => "UNKNOWN");
  if (cur === "QUEUED" || cur === "RUNNING") return { state: cur.toLowerCase(), dedup: true };
  const got = await kaggle(env, "GetKernel", {
    userName: KAGGLE_USER, kernelSlug: KAGGLE_SLUG,
  });
  const meta = got.metadata || {};
  const source = (got.blob || {}).source;
  if (!source) throw new Error("GetKernel 未返回 notebook 源码");
  const resp = await kaggle(env, "SaveKernel", {
    slug: `${KAGGLE_USER}/${KAGGLE_SLUG}`,
    newTitle: meta.title || "Kaggle_Multi_LLM_Hub",
    text: source,
    language: meta.language || "python",
    kernelType: meta.kernelType || "notebook",
    isPrivate: true,
    enableGpu: true,
    enableInternet: true,
    machineShape: "NvidiaTeslaT4",
    datasetDataSources: meta.datasetDataSources || [],
    kernelDataSources: meta.kernelDataSources || [],
    competitionDataSources: meta.competitionDataSources || [],
    modelDataSources: meta.modelDataSources || [],
    categoryIds: meta.categoryIds || [],
  });
  if (resp.error) throw new Error("SaveKernel: " + resp.error);
  return { state: "queued", version: resp.versionNumber || null };
}

const BOOT_PAGE = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kaggle 对话</title><style>
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
background:#f5f1ea;color:#2b2620;display:flex;min-height:100vh;align-items:center;justify-content:center}
.card{background:#fffdf9;border:1px solid #e6ddd0;border-radius:20px;padding:44px 40px;max-width:440px;
width:calc(100% - 32px);text-align:center;box-shadow:0 12px 40px rgba(80,60,30,.10)}
h1{font-size:26px;margin:0 0 6px}.accent{color:#d97757}
p{color:#7a6f60;line-height:1.7;margin:10px 0}
#status{font-size:15px;margin:22px 0 6px;min-height:24px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:#c9bda9;margin-right:8px}
.dot.on{background:#d97757;animation:pulse 1.2s infinite}
@keyframes pulse{50%{opacity:.35}}
button{background:#d97757;color:#fff;border:0;border-radius:14px;padding:15px 44px;font-size:17px;
cursor:pointer;margin-top:16px}button:disabled{background:#d8c9b8;cursor:default}
.small{font-size:13px;color:#a2947f}
</style></head><body><div class="card">
<h1>✳ Kaggle <span class="accent">对话</span></h1>
<p>千问4 无审版 · 双 T4 本地推理</p>
<div id="status"><span class="dot"></span><span id="st">正在检查状态…</span></div>
<button id="btn" disabled>开机</button>
<p class="small">开机约需 3 分钟（GPU 排队时更久），就绪后自动进入聊天。<br>闲置 30 分钟自动关机省配额。</p>
</div><script>
const btn=document.getElementById('btn'),st=document.getElementById('st'),dot=document.querySelector('.dot');
let booting=false;
async function poll(){
  try{
    const r=await fetch('/__boot/status');const d=await r.json();
    if(d.state==='ready'){st.textContent='已就绪，正在进入…';location.reload();return;}
    if(d.state==='queued'){booting=true;dot.className='dot on';st.textContent='已提交，正在 GPU 队列排队…';}
    else if(d.state==='running'){booting=true;dot.className='dot on';st.textContent='机器已启动，模型加载中…';}
    else if(d.state==='error'){booting=false;dot.className='dot';st.textContent='上次运行出错，可重新开机';}
    else{booting=false;dot.className='dot';st.textContent='模型未启动';}
  }catch(e){st.textContent='状态检查失败，重试中…';}
  btn.disabled=booting;btn.textContent=booting?'开机中…':'开机';
  setTimeout(poll,5000);
}
btn.onclick=async()=>{
  btn.disabled=true;btn.textContent='开机中…';dot.className='dot on';st.textContent='正在提交开机…';
  try{
    const r=await fetch('/__boot/start',{method:'POST'});const d=await r.json();
    if(!r.ok)throw new Error(d.error||r.status);
    booting=true;
  }catch(e){st.textContent='开机失败：'+e.message;btn.disabled=false;btn.textContent='重试开机';}
};
poll();
</script></body></html>`;

function json(obj, code = 200) {
  return new Response(JSON.stringify(obj), {
    status: code, headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const email = request.headers.get("Cf-Access-Authenticated-User-Email") || "";
    const isOwner = email.toLowerCase() === OWNER.toLowerCase();

    if (url.pathname === "/__boot/status") {
      if (await probeOrigin(env)) return json({ state: "ready" });
      try {
        const s = await kernelStatus(env);
        const map = { QUEUED: "queued", RUNNING: "running", ERROR: "error" };
        return json({ state: map[s] || "off", kaggle: s });
      } catch (e) { return json({ state: "off", error: String(e.message || e) }); }
    }

    if (url.pathname === "/__boot/start") {
      if (request.method !== "POST") return json({ error: "method" }, 405);
      if (!isOwner) return json({ error: "未授权" }, 403);
      if (await probeOrigin(env)) return json({ state: "ready" });
      try { return json(await boot(env)); }
      catch (e) { return json({ error: String(e.message || e) }, 502); }
    }

    // 其余请求透传到隧道后端；后端没开机时根路径给开机页
    if (await probeOrigin(env)) {
      const headers = new Headers(request.headers);
      headers.delete("host");
      headers.set("CF-Access-Client-Id", env.CF_ACCESS_CLIENT_ID);
      headers.set("CF-Access-Client-Secret", env.CF_ACCESS_CLIENT_SECRET);
      const resp = await fetch(ORIGIN + url.pathname + url.search, {
        method: request.method, headers,
        body: ["GET", "HEAD"].includes(request.method) ? undefined : request.body,
        redirect: "manual",
      });
      if (resp.status !== 530 && resp.status !== 1033) return resp;
      readyCacheUntil = 0;
    }
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/index.html")) {
      return new Response(BOOT_PAGE, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    }
    return json({ error: "模型未启动，请先开机" }, 503);
  },
};
