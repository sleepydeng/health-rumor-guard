# 本地 Ollama 配置与测试指南（Windows）

本项目把大模型作为必需组件。没有云端 API Key 时，可以用 Ollama 在本机跑一个 OpenAI-compatible 端点。

> 本机实测环境：Windows 11，Ryzen 5 7500F，16GB 内存，无独立显卡，Ollama 0.14.2 + `qwen2.5:3b`，样例端到端约 3.6 秒。建议先用 3B 跑通流程，再视质量换 7B。

---

## 1. 安装 Ollama

### 方式 A：官方安装包（推荐，网络允许时）

从 <https://ollama.com/download/windows> 下载 `OllamaSetup.exe`，双击安装。

或使用 winget：

```powershell
winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
```

### 方式 B：Microsoft Store / winget 商店源

如果 GitHub 下载被网络拦截，可使用：

```powershell
winget install --id XPFCC4NZH2B006 --source msstore --accept-source-agreements --accept-package-agreements
```

安装后确认程序路径通常为：

```text
C:\Users\<用户名>\AppData\Local\Programs\Ollama\ollama.exe
```

> Microsoft Store 版本可能较旧；若 OpenAI 兼容接口异常，请优先从官网安装最新版。
>
> 安装完成后请**新开一个终端**，让 PATH 生效。若提示 `ollama: command not found`，直接用完整路径，或执行：
>
> ```powershell
> $env:Path += ";$env:LOCALAPPDATA\Programs\Ollama"
> ```

---

## 2. 启动并拉取模型

Ollama 安装后通常会自动启动后台服务。检查：

```powershell
ollama --version
ollama list
```

拉取 3B 模型（约 1.9GB）：

```powershell
ollama pull qwen2.5:3b
```

如果希望更好的 JSON 质量（约 4.7GB，CPU 推理更慢）：

```powershell
ollama pull qwen2.5:7b
```

查看已下载模型：

```powershell
ollama list
```

确认服务端口：

```powershell
curl http://127.0.0.1:11434/api/tags
```

应返回包含 `models` 的 JSON。

---

## 3. 配置项目 `.env`

在项目根目录创建 `.env`（可复制 `.env.example`）：

```ini
HRG_LLM_BASE_URL=http://127.0.0.1:11434/v1
HRG_LLM_API_KEY=
HRG_LLM_MODEL=qwen2.5:3b
HRG_LLM_TIMEOUT=180
HRG_LLM_TEMPERATURE=0.1
HRG_ALLOW_DEGRADED=0
```

说明：

- 本地 Ollama 不需要 API Key，留空即可；
- `/v1` 是 Ollama 的 OpenAI 兼容路径；
- CPU 推理首次加载较慢，`HRG_LLM_TIMEOUT` 建议 180 秒；
- 如果换 7B，把 `HRG_LLM_MODEL` 改成 `qwen2.5:7b`。

也可以不写 `.env`，用 PowerShell：

```powershell
$env:HRG_LLM_BASE_URL="http://127.0.0.1:11434/v1"
$env:HRG_LLM_MODEL="qwen2.5:3b"
$env:HRG_LLM_TIMEOUT="180"
```

---

## 4. 先跑连接自检

```powershell
python scripts/check_llm.py
```

成功时会输出：

```text
[成功] 模型已连通
  耗时      : 12.3s
  判定建议  : 谣言（置信度 ...）
  标签建议  : {...}
```

失败时按提示排查：

| 报错 | 处理 |
|---|---|
| 连接被拒绝 | Ollama 没启动：运行 `ollama serve` 或打开 Ollama 应用 |
| model not found | 没拉模型：`ollama pull qwen2.5:3b` |
| 超时 | 首次加载慢：把 `HRG_LLM_TIMEOUT` 调到 300；或改用 3B |
| 返回非 JSON | 换 `qwen2.5:7b`；或缩短输入文本；温度保持 0.1 |
| `ollama` 找不到 | 新开终端，或用完整路径/把安装目录加入 PATH |

---

## 5. 启动项目

```powershell
cd "C:\Users\Administrator\Desktop\综合挑战实践"
python app.py
```

打开 <http://127.0.0.1:8000>。

顶部应显示 **LLM + 规则 + RAG**；如果显示黄色“降级模式”，说明 `.env` 没被读取或模型没配置成功。

也可以命令行测试：

```powershell
python cli.py analyze --text "高血压不用吃药，拍打就能根治" --platform 抖音 --views 100000
```

---

## 6. 常用 Ollama 命令

```powershell
ollama list                 # 已下载模型
ollama ps                   # 正在运行的模型
ollama stop qwen2.5:3b      # 停止模型
ollama serve                # 手动启动服务
ollama pull qwen2.5:7b      # 拉取 7B
ollama rm qwen2.5:3b        # 删除模型
```

---

## 7. 性能与质量建议

| 模型 | 体积 | 16GB CPU 体验 | 建议 |
|---|---:|---|---|
| qwen2.5:3b | ~1.9GB | 较快，适合跑通 | 默认 |
| qwen2.5:7b | ~4.7GB | 较慢但 JSON 更稳 | 追求质量时 |
| deepseek-r1:7b | ~4.7GB | 有推理过程，可能更慢 | 不建议用于严格 JSON |

- 本地模型只影响“语义复核”质量；风险分仍由规则引擎计算。
- 如果模型输出 JSON 不稳定，优先换 7B、降低温度、缩短输入，而不是改评分规则。
- 生产环境建议使用有 SLA 的云端模型或 GPU 部署。
- 若启用实验性 `HRG_CLAIM_MODE=claims/always`，本地模型需要连续完成“主张抽取 + 主张核验”两次 JSON 调用；建议把 `HRG_LLM_TIMEOUT` 调到 180、`HRG_CLAIM_MAX` 调到 3，并保持 `HRG_LLM_JSON_MODE=0`（除非确认 Ollama 支持 JSON mode）。小模型两阶段 JSON 稳定性通常低于单次复核，默认不要开启。

---

## 8. 隐私说明

使用本地 Ollama 时，输入文本只在本机与 `127.0.0.1:11434` 之间传输，不经过云端；但模型本身仍可能记录日志。请勿输入真实患者可识别信息。
