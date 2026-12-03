# mem0_setup

**mem0 本地部署 + MCP 接入 Claude Code，实现跨会话持久记忆。**

参照 [mem0ai/mem0](https://github.com/mem0ai/mem0)（本仓库基于 mem0ai 2.2.1）。目标是**完全本地**跑通 mem0：记忆抽取、向量化、存储全在本机，数据不出磁盘；通过自写 MCP 服务器让 Claude Code 在多会话间记住用户偏好、项目事实等长期信息。

## 架构

```
Claude Code ──http(MCP :8090/mcp)──> mem0_mcp_server.py ──> mem0 库
                                                   ├─ 记忆抽取 LLM: Ollama (localhost:11434)
                                                   │   （可选：云端 GLM / DeepSeek）
                                                   ├─ 向量化: sentence-transformers 本地模型
                                                   ├─ 向量库: ChromaDB   (db/chroma)
                                                   └─ 历史记录: SQLite   (db/history.db)
```

默认方案（Ollama + 本地 embedding）整条链路不出本机。LLM 也可换云端 GLM / DeepSeek（OpenAI 兼容接口直连，无需网关），代价是抽取那一步的对话文本会上云。

## 目录结构

```
mem0_setup/
└── windows/               # Windows 11 原生部署（详见其 README.md）
    ├── README.md          # 完整部署指南（从零到接入 Claude Code）
    ├── mem0_mcp_server.py # MCP 服务器（streamable-http 常驻，可切 stdio）
    ├── start_mem0_server.bat
    ├── requirements.txt
    ├── config/            # mem0 配置样例
    │   ├── mem0_config.json           # 默认：Ollama 直连
    │   ├── mem0_config_glm.json       # 可选：智谱 GLM 云端
    │   └── mem0_config_deepseek.json  # 可选：DeepSeek 云端
    ├── scripts/
    │   └── test_mem0.py   # 冒烟测试（预检 + add/search/get_all/delete）
    └── db/                # 运行时生成：ChromaDB 向量库 + SQLite 历史
```

## LLM 方案（三选一）

| 方案 | 配置样例 | 说明 |
|------|---------|------|
| Ollama 本地（默认） | `mem0_config.json` | 完全离线；需装 Ollama 并拉模型（约 1.9 GB） |
| GLM 云端 | `mem0_config_glm.json` | 智谱 OpenAI 兼容接口直连，仅需 API Key |
| DeepSeek 云端 | `mem0_config_deepseek.json` | DeepSeek OpenAI 兼容接口直连，仅需 API Key |

换 LLM 不影响向量库与历史库；embedding 默认用本地模型（bge-small-zh-v1.5，约 100 MB）。

## 快速开始（Windows 11）

```powershell
cd windows
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# 安装 Ollama + 模型，复制配置样例，然后：
python scripts\test_mem0.py     # 冒烟测试
.\start_mem0_server.bat         # 启动 MCP 服务 (http://127.0.0.1:8090/mcp)
claude mcp add --transport http mem0 http://127.0.0.1:8090/mcp
```

完整步骤（依赖安装、Ollama 配置、embedding 方案选择、排错、卸载）见 **[windows/README.md](windows/README.md)**。
