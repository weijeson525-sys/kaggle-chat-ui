# Notebook 第 1 格 MODELS 定义（阵容 2026-12-14，老板批准）
# 主力千问4无审 MaxQ-32GB + 安全档 Flint 无审 Q4_K_M；其余模型已撤
MODEL = "qwen4u"  # 默认开机模型：qwen4u / flint
MODELS = {
    "qwen4u": {
        "name": "千问4无审 MaxQ-32GB · 主力",
        "hf": "Synchopate/Qwen4-35B-A3B-MaxQ-Abliterated-GGUF",
        "hf_file": "Synchopate-Qwen4-35B-A3B-Abliterated-MaxQ-32GB.gguf",
        "sampling": {"temp": 0.7, "top_p": 0.95, "top_k": 20, "max_tokens": 8192},
    },
    "flint": {
        "name": "Flint 40B无审 Q4_K_M · 安全/编码专员",
        "hf": "dima6312/Flint-40B-A2.5B-abliterated-GGUF:Q4_K_M",
        "sampling": {"temp": 1.0, "top_p": 0.95, "top_k": 20, "max_tokens": 16384},
    },
}
SELECTED = MODELS[MODEL]
