# mem0 本地部署指南（Windows 11）—— 接入 Claude Code 实现持久记忆

> 参照项目: <https://github.com/mem0ai/mem0>
> 目标: **完全本地**安装 mem0（不使用任何云端服务），数据全部保存在本机磁盘，并通过 MCP 接入 Claude Code，让 Claude Code 拥有跨会话的长期记忆。
> 本文档编写时基于 mem0ai 2.2.1（2026-11 最新版）。
> 目录说明: 本目录（`windows\`）为 Windows 11 原生部署；同级目录（如 `ubuntu\`）可放其他平台的部署（Docker 等），互不影响。

---

## 0. 方案概览

### 0.1 架构

```
Claude Code ──http(MCP :8090/mcp)──> mem0_mcp_server.py ──> mem0 库
                                                   ├─ 记忆抽取 LLM: Ollama (localhost:11434)
                                                   │   （可选：云端 GLM / DeepSeek，见 3.1）
                                                   ├─ 向量化(embedding): sentence-transformers 本地模型
                                                   ├─ 向量库: ChromaDB   (.\db\chroma)
                                                   └─ 历史记录: SQLite   (.\db\history.db)
```

默认方案（Ollama + 本地 embedding）下，整条链路（Claude Code 与本机 MCP 服务器之间除外）不出本机：不调用 OpenAI/Anthropic 等云端 API，向量库与历史库都是本地文件（都在 `.\db\`）。选 3.1 的云端 LLM 时，抽取那一步的对话文本会发到对应厂商。

### 0.2 为什么必须有一个 LLM（默认用 Ollama）

mem0 的工作方式：调用一个 **LLM** 从对话文本中抽取"值得记忆的事实"，再决定新增/更新/删除哪条记忆。没有 LLM，`add()` 无法工作。LLM 二选一，换哪个都不影响向量库（LLM 只管抽取，不管存储）：

- **默认：本机 Ollama**（第 4 节）—— 完全离线，需要装 Ollama 并拉一个模型，**Ollama 是默认方案的必要组件**。
- **可选：云端 GLM / DeepSeek**（第 3.1 节）—— 两家都提供 OpenAI 兼容接口，mem0 直连，本机不装 Ollama，也不需要任何网关软件；代价是抽取时对话文本会上云，见该节说明。

### 0.3 组件清单与必要性

| 组件 | 作用 | 必要性 |
|------|------|--------|
| Python 3.12 独立 venv | 隔离运行环境 | 必需（本机已有 3.12.4） |
| mem0ai | 记忆管理库 | 必需 |
| chromadb | 本地向量库（持久化到磁盘） | 必需 |
| sentence-transformers (+torch CPU) | 本地 embedding 模型 | 必需 |
| ollama（python 包） | mem0 调 Ollama 服务的客户端 | 必需（默认方案） |
| mcp（python 包） | 自写 MCP 服务器框架 | 必需 |
| Ollama（Windows 服务） | 本地 LLM 推理 | 默认方案必需；选 3.1 云端 LLM 不需要 |
| qwen2.5:3b 模型 | 抽取记忆的 LLM（支持中文） | 默认方案必需（约 1.9 GB） |
| GLM / DeepSeek API Key | 云端 LLM（OpenAI 兼容接口直连）；GLM 另有云端 embedding 可选 | **可选**（LLM 见 3.1，GLM embedding 见 3.2 方案 ②；无需安装软件） |

**刻意不安装**（满足"不必要的软件不装"）：

- Docker Desktop / OpenMemory（mem0 官方本地服务方案，重、依赖 Docker + WSL2，功能重复）
- Neo4j / 图记忆（graph memory，mem0 可选功能，一般用不到）
- Qdrant Server（mem0 核心依赖会自动装 qdrant-client 这个**客户端库**，属正常现象，不用管；我们用 Chroma 存向量）
- 任何云服务的 API Key —— 例外：选 3.1 即接受对话文本发到智谱 / DeepSeek 云端，见该节隐私说明

### 0.4 磁盘与内存预估

| 项目 | 体积 |
|------|------|
| venv 依赖（含 torch CPU 轮等） | 约 3 GB |
| Ollama qwen2.5:3b 模型 | 约 1.9 GB |
| embedding 模型（首次自动下载） | 约 100 MB |
| 运行内存 | qwen2.5:3b 约需 3~4 GB（纯 CPU 可跑） |

> 选 3.1 云端 LLM 时不装 Ollama，没有 qwen2.5:3b 这两项磁盘与内存开销；云端按量计费。

---

## 1. 前置条件

- Windows 11，已装 Python 3.12（本机为 `C:\Python312\python.exe`，`py` 启动器可用；命令行验证：`py -0p`）。若没有，去 <https://www.python.org/downloads/windows/> 装 3.12 并勾选 "py launcher"。
- 能访问外网下载 pip 包与模型（慢的话见 [FAQ](#10-常见问题-faq) 的镜像方案）。

以下命令默认在 **PowerShell** 中执行（cmd 会单独注明），工作目录一律是本目录（`windows\`，即本 README 所在目录）—— **本文所有相对路径都以它为基准**。先切换过去：

```powershell
cd <本目录>    # 换成 windows\ 的绝对路径
```

---

## 2. 步骤一：创建独立 Python 环境

用 venv 在项目目录内建独立环境（不污染系统 Python、不用 Anaconda）：

```powershell
py -3.12 -m venv .venv
```

激活（三种终端任选其一，后续步骤都在激活状态下执行）：

```powershell
# PowerShell:
.venv\Scripts\Activate.ps1
```

```bat
:: cmd:
.venv\Scripts\activate.bat
```

```bash
# Git Bash:
source .venv/Scripts/activate
```

> PowerShell 若报"禁止运行脚本"：先执行 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，选 Y。

激活成功后命令行前面会出现 `(.venv)` 前缀。验证：

```powershell
python --version   # 应显示 Python 3.12.x
where.exe python   # 第一个应指向本目录下的 .venv\Scripts\python.exe
```

**uv 等价写法**（如果已装 uv）：

```powershell
uv venv --seed --python 3.12 .venv     # --seed 装入 pip，之后可照抄本文所有 pip 命令
uv pip install -r requirements.txt     # 或不激活直接用 uv pip，速度快
```

产物路径与 py launcher 方式完全相同（`.venv\Scripts\python.exe`），第 7 节 MCP 注册命令不受影响。

---

## 3. 步骤二：安装依赖包

```powershell
pip install -r requirements.txt
```

requirements.txt 内容（已放在本目录）：

```text
mem0ai==2.2.1
chromadb==1.5.9
sentence-transformers==6.3.0
ollama==0.6.3
mcp==2.3.0
```

（全部钉死版本，保证与本文档行为一致；日后升级自行改版本号并回归跑一遍第 6 节测试。）

说明：

- `chromadb`、`sentence-transformers`、`ollama` 不在 mem0ai 的核心依赖里（分别属于其 extras `vector-stores` / `extras` / `llms`），必须显式安装。
- **不要**用 `pip install mem0ai[vector-stores]` —— 那会把 Milvus/Elasticsearch/Cassandra 等一堆用不到的向量库全家桶装进来。
- `pip install` 过程会自动带上 torch 的 CPU 版、qdrant-client（mem0 核心依赖，本方案不用它，装上无妨）。

网络慢可用清华镜像：

```powershell
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

验证安装：

```powershell
python -c "import mem0, chromadb, sentence_transformers, ollama, mcp; print('deps ok')"
```

### 3.1 (可选) 改用云端 LLM：GLM / DeepSeek

> 默认方案直连本机 Ollama，**本节可整体跳过**。本节用于：想要更强的抽取质量，或本机不想装 Ollama。GLM（智谱）与 DeepSeek 都提供 **OpenAI 兼容接口**，mem0 直连即可 —— 不装 Ollama、不装任何网关软件，只需要一个 API Key。

**前提代价（先想清楚再选）**：LLM 在云端，`add()` 抽取记忆时**对话文本会发到智谱 / DeepSeek 的服务器**，这偏离"数据不出本机"目标。embedding 仍用本地 sentence-transformers（第 3.2 节方案 ③），所以只有抽取这一步上云；按量计费，以各家价格页为准。

1) 申请 API Key：<https://bigmodel.cn>（智谱）或 <https://platform.deepseek.com>（DeepSeek）。

2) 只替换 `config\mem0_config.json` 的 `llm` 段；`embedder` / `vector_store` / `history_db_path` 不动（完整配置见第 5 节）。本目录已备好两份完整样例：`config\mem0_config_glm.json`、`config\mem0_config_deepseek.json` —— 填上 `api_key` 后，用它的 `llm` 段替换 `config\mem0_config.json` 里的同名段（样例其余三段与第 5 节默认配置相同，直接整份覆盖也行；覆盖前记得备份原文件）。

GLM（智谱）：

```json
"llm": {
  "provider": "openai",
  "config": {
    "model": "glm-5.4",
    "openai_base_url": "https://open.bigmodel.cn/api/paas/v4",
    "api_key": "<智谱 API Key>",
    "temperature": 0.1,
    "max_tokens": 2000
  }
}
```

DeepSeek：

```json
"llm": {
  "provider": "openai",
  "config": {
    "model": "deepseek-flash",
    "openai_base_url": "https://api.deepseek.com",
    "api_key": "<DeepSeek API Key>",
    "temperature": 0.1,
    "max_tokens": 2000
  }
}
```

| 键 | 说明 |
|----|------|
| `llm.provider` = `openai` | 两家都兼容 OpenAI 协议，所以 provider 统一写 `openai`；实际连哪家由 `openai_base_url` 决定 |
| `llm.config.model` | 模型名。GLM：`glm-5.4`、`glm-5.3-flash` 等；DeepSeek：`deepseek-flash`、`deepseek-v4-pro`。以各家文档的模型列表为准 |
| `llm.config.openai_base_url` | GLM 填 `https://open.bigmodel.cn/api/paas/v4`；DeepSeek 填 `https://api.deepseek.com`（末尾带不带 `/v1` 都可以，`https://api.deepseek.com/v1` 同样可用） |
| `llm.config.api_key` | 对应平台的 API Key（两家的 key 不通用） |

说明：

- 不用额外装包：`openai` 是 mem0ai 的核心依赖，前面的 `pip install -r requirements.txt` 已随 mem0ai 装好。
- 环境里不要设 `OPENROUTER_API_KEY`：mem0 的 openai provider 一看到它就会改走 OpenRouter、忽略这里配置的地址和 key（冒烟测试的预检会拦下这种情况）。
- mem0 抽取用的是 **JSON 输出模式**（请求带 `response_format: {"type": "json_object"}`），不是 tool calling。GLM、DeepSeek 的接口都支持；换成表外其他模型前，先确认它也支持。
- `max_tokens` 是单次输出上限。`add` 抽取结果为空或 JSON 不完整时，先调大它再试。
- 换模型、换厂商、换回 Ollama 都只改 `llm` 这一段（Ollama 的写法见第 5 节），**不需要重建向量库**（LLM 只管抽取，不管存储）。
- 其他 OpenAI 兼容服务（局域网自建网关等）同理：改 `model` / `openai_base_url` / `api_key` 三个键即可。无鉴权的服务，`api_key` 随便填一个非空、纯 ASCII 且不以 `<` 开头的值（如 `sk-local`）。
- 填过 `api_key` 的文件（样例和 `config\mem0_config.json`）都不要提交到公开仓库，提交前改回占位符。

3) 验证连通性（返回模型列表 JSON 即通）：

```powershell
curl.exe https://open.bigmodel.cn/api/paas/v4/models -H "Authorization: Bearer <智谱 API Key>"
curl.exe https://api.deepseek.com/models -H "Authorization: Bearer <DeepSeek API Key>"
```

> 用 `curl.exe`，别用 `curl`——PowerShell 5.1 里 `curl` 是 Invoke-WebRequest 的别名，不认 `-H` 参数。

走本节的话，**第 4 节（安装 Ollama）整节跳过**，后续步骤相同：冒烟测试（第 6 节）的预检请求的就是上面这两个 `/models` 接口。

### 3.2 embedding 方案选择（部署时按需挑一个）

| 方案 | 配置（`embedder` 段） | 中文质量 | 隐私 | 成本 | 本地占用 | 备注 |
|------|----------------------|----------|------|------|----------|------|
| ① multilingual-MiniLM-L12（sentence-transformers） | `provider: huggingface`，`model: "paraphrase-multilingual-MiniLM-L12-v2"` | 中 | ✅ 全离线 | 免费 | 模型 470MB + torch | 中英混合对话可换它，只改 model |
| ② GLM embedding-3（直连智谱 API） | 见下 | 好 | ❌ 上云 | 按量（约 ¥0.0005/千token） | 零推理 | 团队同构/全 GLM 统一时选 |
| ③ bge-small-zh-v1.5 本地（现默认） | `provider: huggingface`（已是） | 轻量里最佳中文 | ✅ 全离线 | 免费 | 仅 ~100MB 模型 | **中文场景本地首选**，CPU 毫秒级，无需显卡 |
| ④ bge-m3 本地 | `provider: huggingface`，`model: "BAAI/bge-m3"` | 强（多语言、8192 长文本） | ✅ 全离线 | 免费 | ~2GB 模型，推理慢 | 机器好且追极致质量再选 |
| ⑤ Ollama embedding | `provider: ollama`，见下 | 看模型（nomic 英文好；bge-m3 中文强） | ✅ 全离线 | 免费 | 复用 Ollama | **零新增依赖**（不用 torch），缺模型自动拉；**需本机已装 Ollama**（默认路径；走 3.1 云端 LLM 且未装 Ollama 者不适用） |
| ⑥ OpenAI text-embedding-3 | `provider: openai` 指向对应端点 | 好 | ❌ 上云 | small $0.02/M tok（large 约 $0.13/M） | 零推理 | 已有 OpenAI 渠道才考虑 |

各方案配置块（换任何一个都要**删 `db\chroma\` 重建**；② 是云端方案，需智谱 API Key）：

```json
// ②：智谱云端 embedding，OpenAI 兼容接口直连
"embedder": {
  "provider": "openai",
  "config": {
    "model": "embedding-3",
    "openai_base_url": "https://open.bigmodel.cn/api/paas/v4",
    "api_key": "<智谱 API Key>",
    "embedding_dims": 1024
  }
}

// ① 或 ④：只改 model，维度自动检测，其余不动（① 的 model 填 "paraphrase-multilingual-MiniLM-L12-v2"）
"embedder": { "provider": "huggingface", "config": { "model": "BAAI/bge-m3" } }

// ⑤：复用本机 Ollama（nomic-embed-text 英文；中文换 bge-m3 并按下行设维度）
"embedder": {
  "provider": "ollama",
  "config": {
    "model": "nomic-embed-text",
    "ollama_base_url": "http://localhost:11434",
    "embedding_dims": 512
  }
}
```

> ② 注意：`embedding_dims` 显式写了才会向智谱传 `dimensions` 参数指定维度（官方范围 256~2048，不传默认 2048）。Windows 的 Chroma 没有 pgvector 那种 2000 维索引限制，1024 或 2048 都行；1024 省一半存储，质量损失很小。
>
> ② **隐私权衡**：GLM embedding 会把记忆文本发到智谱云，与"数据不出本机"目标冲突。默认建议保留本地 sentence-transformers（免费、离线）；只有明确想要"全 GLM 统一"时再换。
>
> ⑤ 注意：Ollama embedder 的 `embedding_dims` 默认 512；换 `bge-m3` 必须显式写 `"embedding_dims": 1024`（它输出 1024 维），否则维度错配。模型不在本地会自动 `ollama pull`（nomic 约 270MB，bge-m3 约 1.2GB）。
> 所有本地方案（①③④⑤）CPU 足够，无需显卡；只有海量批量向量化才有 GPU 价值。

**切换步骤**（从当前方案换到 ①③④⑤ 任何一个，或换到 ②）：

```powershell
# 1. 退出 Claude Code（MCP 进程占着 db 句柄）
# 2. 编辑 config\mem0_config.json 的 embedder 段为上表所选方案
# 3. 删除旧向量库，重建由脚本自动完成
Remove-Item -Recurse -Force .\db\chroma
# 4. 重跑冒烟测试（首次会下载/拉取新模型）
python scripts\test_mem0.py
# 5. 全部通过后重启 Claude Code，MCP 服务器下次调用即用新 embedding
```

`db\history.db`（增删改历史）不受换 embedding 影响，无需删。

---

## 4. 步骤三：安装 Ollama 与本地模型

> 走 3.1（云端 LLM：GLM / DeepSeek）的，**本章整节跳过**——LLM 在云端，本机不装 Ollama。

1) 安装 Ollama（winget，或去 <https://ollama.com/download/windows> 下安装包）：

```powershell
winget install -e --id Ollama.Ollama
```

安装完 Ollama 会常驻后台（系统托盘），服务地址 `http://localhost:11434`。验证：

```powershell
curl.exe http://localhost:11434/api/tags
```

2) 拉取模型。选 **qwen2.5:3b**：中文好、纯 CPU 可跑（mem0 抽取走 Ollama 的 JSON 模式，不需要 tool calling，见 3.1）：

```powershell
ollama pull qwen2.5:3b
```

3) 验证模型能对话：

```powershell
ollama run qwen2.5:3b "用一句话介绍你自己"
```

回车后模型回答，输入 `/bye` 退出。

> 机器内存充裕（>=16 GB）且想要更好的抽取质量，可换 `qwen2.5:7b`（约 4.7 GB），同时把 `config\mem0_config.json` 里的 `model` 改成 `qwen2.5:7b`。**换任何模型后，都重跑一遍第 6 节冒烟测试，确认 JSON 抽取正常。**

---

## 5. 步骤四：mem0 配置（默认：Ollama 直连）

配置文件 `config\mem0_config.json`（默认方案内容如下，逐键解释；`llm` 段换成 GLM / DeepSeek 的写法见第 3.1 节）：

```json
{
  "llm": {
    "provider": "ollama",
    "config": {
      "model": "qwen2.5:3b",
      "ollama_base_url": "http://localhost:11434",
      "temperature": 0.1,
      "max_tokens": 2000
    }
  },
  "embedder": {
    "provider": "huggingface",
    "config": {
      "model": "BAAI/bge-small-zh-v1.5"
    }
  },
  "vector_store": {
    "provider": "chroma",
    "config": {
      "collection_name": "mem0_claude",
      "path": "db/chroma"
    }
  },
  "history_db_path": "db/history.db"
}
```

| 键 | 说明 |
|----|------|
| `llm.provider` = `ollama` | 记忆抽取用的 LLM 走本机 Ollama |
| `llm.config.ollama_base_url` | Ollama 服务地址（键名必须是 `ollama_base_url`） |
| `embedder.provider` = `huggingface` | 不设 `huggingface_base_url` 时，用本地 sentence-transformers 跑 embedding，**不出网** |
| `embedder.config.model` | 中文模型 bge-small-zh-v1.5（约 100 MB）。embedding 维度由模型自动检测，无需手填 |
| `vector_store.provider` = `chroma` | 本地向量库 |
| `vector_store.config.path` | 向量数据落盘目录，相对路径（基准见下方说明；正斜杠 `/` 在 Windows 下合法，避免 JSON 转义问题） |
| `history_db_path` | 每次增删改的历史记录 SQLite 路径（mem0 自带审计能力），同样是相对路径，基准同 `path` |

> 网上旧教程会写 `embedding_model_dims` 键 —— 当前版本 Chroma 配置已无此键，不要抄。

> **相对路径的基准**：`db/chroma`、`db/history.db` 这类相对路径，由 `mem0_mcp_server.py` 和 `scripts\test_mem0.py` 统一按**脚本所在目录**（`windows\`）解析后再交给 mem0，与启动时的工作目录无关 —— 换目录启动也不会另建一个空库。注意 mem0 自身只会按进程工作目录解析相对路径，所以不要绕开这两个脚本、拿这份配置直接调 `Memory.from_config`。
>
> 本文的命令仍约定在 `windows\` 下执行（第 1 节）；`start_mem0_server.bat` 双击或用任务计划程序拉起都可以；stdio 模式的注册命令要把 `<本目录>`（两处）换成绝对路径，见 7.4。

---

## 6. 步骤五：冒烟测试（先跑通 mem0 本身）

先**关闭 mem0 遥测**（mem0 默认向 PostHog 上报匿名使用事件，与"全本地"目标不符）。两条都要执行——setx 管以后（新开的终端/应用才生效），`$env:` 管当前终端马上生效：

```powershell
setx MEM0_TELEMETRY False
$env:MEM0_TELEMETRY = "False"
```

> 由 Claude Code 拉起的 MCP 服务器要等**重启 Claude Code 后**才会继承到 setx 写入的值。

首次运行会自动下载 embedding 模型（约 100 MB，存到 `%USERPROFILE%\.cache\huggingface`）。国内网络先设 HF 镜像：

```powershell
$env:HF_ENDPOINT = "https://hf-mirror.com"    # 仅当前会话生效
# 想永久生效: setx HF_ENDPOINT "https://hf-mirror.com"  (之后重开终端)
```

embedder 不用本地 sentence-transformers 方案（3.2 的 ①③④）时，不会经 HF 下载模型，上面的 HF 镜像设置可跳过。

运行测试（venv 激活状态下）：

```powershell
python scripts\test_mem0.py
```

脚本依次做：LLM 服务连通性预检 → 写入测试记忆 → 语义检索 → 列出全部 → 清理测试数据（可重复跑，不污染真实记忆）。

**预期输出**：`[预检] LLM 服务可访问` → `[1/5] add` 打印出 `{"results": [{"id": "...", "memory": "用户正在验证 mem0 本地部署链路。", "event": "ADD"}]}` 类似内容 → 最后打印 `全部通过`。

脚本带断言：任何一步不符预期（add 无结果、search 零命中、delete 残留、历史库未生成）都会以 `[失败]` 开头退出，不会打印"全部通过"。

看到 `全部通过`，说明 LLM 抽取、embedding、ChromaDB 持久化、SQLite 历史全链路 OK。

（可选）再验证 MCP 工具封装层（直调 4 个工具函数，不经 Claude Code）：

```powershell
python scripts\test_mcp_tools.py
```

---

## 7. 步骤六：接入 Claude Code（MCP，streamable-http 模式）

`mem0_mcp_server.py` 默认以 **streamable-http 常驻服务**运行（一份进程多客户端共享，embedding 模型只加载一次），提供 4 个工具：`save_memory` / `search_memory` / `get_all_memories` / `delete_memory`。

### 7.1 启动服务

双击 `start_mem0_server.bat`（保持窗口开着 = 服务在跑；监听 `127.0.0.1:8090`，可用 `MEM0_MCP_HOST`/`MEM0_MCP_PORT` 环境变量改）。

想开机自启：任务计划程序 → 创建基本任务 → 触发器"登录时" → 操作启动 `start_mem0_server.bat`（窗口会常驻，可改用 `pythonw` 隐藏，不展开）。bat 自己会 `cd` 到所在目录，所以任务的"起始于"留空也行。

### 7.2 注册到 Claude Code

```powershell
claude mcp add --transport http --scope user mem0 http://127.0.0.1:8090/mcp
```

> 只想在某个项目用：cd 到该项目后改 `--scope project`（生成 `.mcp.json`）或默认 local。

验证：

```powershell
claude mcp list     # mem0 一行应显示 ✔ Connected（须先起服务）
```

新开会话输入 `/mcp` 确认能看到 4 个工具。

### 7.3 排错

- `✘ Failed to connect`：九成是服务没起——看 bat 窗口是否在跑，或手动前台起一次看报错：`.venv\Scripts\python.exe mem0_mcp_server.py`（正常应打印监听信息并常驻）。
- 服务在跑仍连不上：`curl -m 5 -X POST http://127.0.0.1:8090/mcp -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"t","version":"0"}}}'` 应返回 serverInfo。
- 首次 `save_memory` 慢几秒到几十秒（首次工具调用才加载 embedding 模型），属正常；服务常驻后不再重复加载。

### 7.4 回退 stdio 模式（每客户端一个进程的老方式）

> 命令里的 `<本目录>` 要换成 `windows\` 的绝对路径：user 级注册对所有项目生效，而相对路径要从哪个目录去找并不确定，只有绝对路径在任何项目下都成立。配置里的数据路径不受影响（按脚本所在目录解析，见第 5 节）。

```powershell
claude mcp remove mem0 -s user
$env:MEM0_MCP_STDIO = "1"   # 并把它写进注册命令的 --env，见下
claude mcp add --scope user --env MEM0_MCP_STDIO=1 mem0 -- <本目录>\.venv\Scripts\python.exe <本目录>\mem0_mcp_server.py
```

> http 与 stdio 的取舍： http 一份模型内存、多端共享、无写库并发竞争；stdio 零常驻（Claude Code 关=全释放）。单人多端默认 http 更优。

---

## 8. 步骤七：让 Claude Code 主动使用记忆

MCP 工具接好后，还需告诉 Claude 什么时候用。把下面片段追加到 `C:\Users\<你>\.claude\CLAUDE.md`（全局用户指令；用记事本打开直接粘贴到文件末尾）：

```markdown
# mem0 长期记忆
已接入 mem0 本地记忆（MCP 工具：save_memory / search_memory / get_all_memories / delete_memory）。
- 开始处理用户任务前：先调用 search_memory 检索与当前任务、当前目录相关的记忆（用户偏好、环境事实、以往决定）。
- 对话中出现值得长期记住的信息（用户偏好、纠错反馈、环境/项目事实、重要决定）时：调用 save_memory 保存，内容写成简洁的中文陈述句，一条记忆一个事实。
- 用户要求"记住/忘记"某事：记住用 save_memory；忘记先 search_memory 找到该条 memory_id 再 delete_memory。
```

之后新开 Claude Code 会话，说一句"记住我习惯用 PowerShell"，然后问"我的终端习惯是什么"——跨会话它应该能答上来。

---

## 9. 数据位置 / 备份 / 重置

| 数据 | 位置 |
|------|------|
| 向量库（记忆本体） | `.\db\chroma\` |
| 增删改历史 | `.\db\history.db` |
| embedding 模型缓存 | `C:\Users\<你>\.cache\huggingface\hub` |
| Ollama 模型 | `C:\Users\<你>\.ollama\models` |

- **备份**：整个 `db\` 目录拷走即可（建议先退出 Claude Code，避免写入中拷贝）。
- **重置全部记忆**：**先退出 Claude Code**（MCP 进程占着 db 句柄，Windows 下删除占用中的文件也可能直接失败），再删掉 `db\` 目录；重启 Claude Code 后的首次工具调用会自动重建目录。
- **只看/清理个别记忆**：让 Claude Code 调 `get_all_memories` / `delete_memory`。

---

## 10. 常见问题 FAQ

**Q1 pip 装 torch 太慢/太大？**
torch CPU 轮约 200~300 MB 下载，解压后整套 venv 约 3 GB，一次性成本。用清华镜像（见第 3 节）。**不要**装 CUDA 版，本方案用不到显卡。

**Q2 embedding 模型下载失败/HF 超时？**
`$env:HF_ENDPOINT = "https://hf-mirror.com"` 后重跑（见第 6 节）。已下载过的模型不会再下。

**Q3 add/search 报 connection refused (11434)？**
Ollama 没在跑。托盘里退出后重开，或手动 `ollama serve`。走 3.1 云端 LLM 的不依赖 11434 端口；预检连不上时按 3.1 第 3) 步用 `curl.exe` 自测，并检查 `api_key` 是否已填、网络或代理是否放行。

**Q4 preflight 提示配置的模型不在列表？**
`ollama pull qwen2.5:3b` 没完成或改了配置没同步，`ollama list` 对照。云端 LLM（3.1）则是 `model` 名与平台不一致，对照平台当前的模型列表改。

**Q5 /mcp 显示 mem0 连接失败？**
按第 7 节手动前台跑服务器脚本看具体报错；十有八九是 venv 里依赖没装全（重跑第 3 节 install），或路径敲错。

**Q6 想换更好的 embedding 模型？**
先看第 3.2 节选型表。改 `config\mem0_config.json` 的 `embedder` 段后，**必须删掉 `db\chroma\` 目录重建**（新旧模型向量维度/空间不通用，混用会报维度不匹配）。

**Q7 想换更大的 LLM？**
`ollama pull qwen2.5:7b` + 改配置 `llm.config.model`。不需要重建向量库（LLM 只管抽取，不管存储）。想换云端 GLM / DeepSeek 见第 3.1 节。

**Q8 数据真的不离开本机吗？**
默认方案（Ollama + 本地 embedding）下是：关闭遥测后（第 6 节 `setx MEM0_TELEMETRY False`），LLM 在 Ollama、embedding 在本地 sentence-transformers、向量/历史在本地文件，剩下的网络流量只有 pip 装包和下载模型（HF/Ollama 模型仓库）。chromadb 自身的匿名遥测已被 mem0 集成层显式关闭（`anonymized_telemetry=False`），无需额外处理。若没关 mem0 遥测，它会向 PostHog（mem0 官方的统计分析服务）发送匿名使用事件——不含你的记忆内容，但确实有出网流量。要求更严格离线的，模型下载齐后可 `setx HF_HUB_OFFLINE 1`，之后不再发任何 HF 元数据请求。选了 3.1 云端 LLM 或 3.2 的方案 ②（GLM embedding）则不算"不离开本机"：对话文本 / 记忆文本会发到对应厂商。

**Q9 隐私上有什么要知道的？**
记忆内容是明文存在 `db\` 里的，任何能读该目录的程序/人都能看。敏感信息自己权衡要不要让 Claude 记。

**Q10 Claude Code 会话里怎么快速检查记忆生效？**
直接说"列出你所有关于我的记忆"（触发 get_all_memories），或 `/mcp` 查看 mem0 服务器的连接状态与工具列表。

**Q11 开着系统代理（Clash 等）时预检/连接报错？**
本地回环请求可能被代理工具劫持。测试脚本对本机回环地址强制直连，云端地址（3.1）则沿用环境/系统代理设置、与实际请求一致；若其他环节仍受影响，`setx NO_PROXY "localhost,127.0.0.1"` 后重开终端，并给代理工具加 localhost 直连规则。

---

## 11. 卸载

1. `claude mcp remove mem0`
2. 删除本目录 `windows\`（或至少删 `.venv\` 与 `db\`）
3. 模型/缓存按需清：`ollama rm qwen2.5:3b`；删 `%USERPROFILE%\.cache\huggingface`；`winget uninstall Ollama.Ollama`（若不再用）
4. 删掉 CLAUDE.md 里第 8 节追加的片段
5. 用过云端 LLM（3.1）：到对应平台停用不再使用的 API Key
