"""mem0 本地记忆 MCP 服务器（默认 Streamable HTTP；可切回 stdio）。

默认以 streamable-http 常驻服务运行（一份进程多客户端共享，embedding 模型只加载一次）：
    python mem0_mcp_server.py
    # 监听 MEM0_MCP_HOST:MEM0_MCP_PORT（默认 127.0.0.1:8090）
    # Claude Code 接入: claude mcp add --transport http mem0 http://127.0.0.1:8090/mcp

切回 stdio 模式（每客户端一个进程，老方式）：
    set MEM0_MCP_STDIO=1 && python mem0_mcp_server.py
    # Claude Code 接入: claude mcp add mem0 -- <python绝对路径> <本脚本绝对路径>

配置文件: 同目录 config/mem0_config.json
路径基准: config 里的相对路径（如 db/chroma）按本脚本所在目录解析，与启动时的工作目录无关
依赖: 见 requirements.txt（安装在本目录的 .venv）
"""

import json
import os
import sys
import threading
from pathlib import Path

# Windows 管道/GBK 控制台下强制 UTF-8 输出，防中文乱码
for _s in (sys.stdout, sys.stderr):
    if _s and hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

from mem0 import Memory

# mcp==2.3.0 走 v2 分支；保留 v1 fallback 是为了兼容日后自行升级/降级 mcp 包的场景
try:
    from mcp.server import MCPServer as _Server  # mcp >= 2.0
    _IS_V2 = True
except ImportError:
    from mcp.server.fastmcp import FastMCP as _Server  # mcp 1.x
    _IS_V2 = False

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config" / "mem0_config.json"
DEFAULT_USER_ID = "default"

# 传输模式：默认 streamable-http 常驻服务；设 MEM0_MCP_STDIO=1 回到 stdio
STDIO_MODE = os.environ.get("MEM0_MCP_STDIO") == "1"
HOST = os.environ.get("MEM0_MCP_HOST", "127.0.0.1")
PORT = int(os.environ.get("MEM0_MCP_PORT", "8090"))

if _IS_V2 or STDIO_MODE:
    mcp = _Server("mem0")
else:  # mcp 1.x：FastMCP 的 host/port 走构造期 settings
    mcp = _Server("mem0", host=HOST, port=PORT)

_memory: "Memory | None" = None
_init_lock = threading.Lock()


def _resolve_path(p: str) -> str:
    """相对路径按脚本所在目录（BASE_DIR）解析；绝对路径原样返回。"""
    path = Path(p)
    return p if path.is_absolute() else str(BASE_DIR / path)


def _load_config() -> dict:
    """读取并校验配置文件，错误时给出可操作的中文提示。"""
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError(
            f"配置文件不存在: {CONFIG_PATH}\n请按 README 第 5 节创建后再启动。"
        )
    except json.JSONDecodeError as e:
        raise RuntimeError(f"配置文件不是合法 JSON: {CONFIG_PATH}\n{e}")
    for key in ("llm", "embedder", "vector_store", "history_db_path"):
        if key not in cfg:
            raise RuntimeError(
                f"配置缺少顶层键 {key!r}: {CONFIG_PATH}\n请对照 README 第 5 节补全。"
            )
    if not ((cfg["vector_store"].get("config") or {}).get("path")):
        raise RuntimeError(
            f"配置缺少 vector_store.config.path: {CONFIG_PATH}\n请对照 README 第 5 节补全。"
        )
    # 相对路径按脚本所在目录解析，而不是进程工作目录：
    # mem0 自身只认工作目录，换个工作目录启动就会悄悄另建一个空库（看起来像记忆全丢）。
    cfg["vector_store"]["config"]["path"] = _resolve_path(cfg["vector_store"]["config"]["path"])
    if cfg.get("history_db_path"):
        cfg["history_db_path"] = _resolve_path(cfg["history_db_path"])
    return cfg


def get_memory() -> Memory:
    """懒加载 Memory 单例（首次调用需加载 embedding 模型，可能较慢）。"""
    global _memory
    if _memory is None:
        with _init_lock:
            if _memory is None:
                cfg = _load_config()
                # 防御性建目录：db\ 被删除后无需手工重建
                Path(cfg["vector_store"]["config"]["path"]).mkdir(
                    parents=True, exist_ok=True
                )
                Path(cfg["history_db_path"]).parent.mkdir(
                    parents=True, exist_ok=True
                )
                _memory = Memory.from_config(cfg)
    return _memory


@mcp.tool()
def save_memory(content: str, user_id: str = DEFAULT_USER_ID) -> str:
    """保存一条长期记忆。content 用简洁中文陈述句（用户偏好、环境事实、项目决定等）。user_id 通常省略（默认 default 命名空间），仅在确需多命名空间隔离时显式传。返回新增/更新的记忆及事件（ADD/UPDATE/NONE）。"""
    result = get_memory().add(content, user_id=user_id)
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def search_memory(query: str, user_id: str = DEFAULT_USER_ID, top_k: int = 5) -> str:
    """按语义检索记忆。query 为自然语言问题或关键词。user_id 通常省略。"""
    result = get_memory().search(query, top_k=top_k, filters={"user_id": user_id})
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def get_all_memories(user_id: str = DEFAULT_USER_ID, top_k: int = 100) -> str:
    """列出指定用户的全部记忆。默认返回前 100 条，更多可传更大的 top_k。user_id 通常省略。"""
    result = get_memory().get_all(filters={"user_id": user_id}, top_k=top_k)
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def delete_memory(memory_id: str) -> str:
    """按 memory_id 删除一条记忆（id 可从 search_memory / get_all_memories 结果中获取）。"""
    result = get_memory().delete(memory_id)
    return json.dumps(result, ensure_ascii=False)


if __name__ == "__main__":
    _load_config()  # 启动即校验配置，避免到首次工具调用才暴露配置错误
    if STDIO_MODE:
        mcp.run()  # stdio 传输
    elif _IS_V2:
        mcp.run(transport="streamable-http", host=HOST, port=PORT)
    else:  # mcp 1.x：host/port 在构造期传入
        mcp.run(transport="streamable-http")
