"""mem0 本地链路冒烟测试。

用法（先激活 venv）:
    python scripts/test_mem0.py

覆盖: LLM 服务连通性预检 -> add -> search -> get_all -> delete -> 复查清空
带断言：任何一步不符合预期立即以非零码退出，不会打印"全部通过"。
"""

import importlib.metadata
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

# Windows 管道/GBK 控制台下强制 UTF-8 输出，防中文乱码
for _s in (sys.stdout, sys.stderr):
    if _s and hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

from mem0 import Memory

BASE = Path(__file__).resolve().parents[1]
CONFIG = BASE / "config" / "mem0_config.json"
USER = "smoke_test"  # 测试专用命名空间，不影响真实记忆


def fail(msg: str) -> None:
    sys.exit(f"[失败] {msg}")


def resolve_path(p: str) -> str:
    """config 里的相对路径以脚本所在目录（windows/）为基准；mem0 自己只会按进程工作目录解析。"""
    path = Path(p)
    return p if path.is_absolute() else str(BASE / path)


def load_config() -> dict:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    cfg["vector_store"]["config"]["path"] = resolve_path(cfg["vector_store"]["config"]["path"])
    if cfg.get("history_db_path"):
        cfg["history_db_path"] = resolve_path(cfg["history_db_path"])
    return cfg


def preflight(cfg: dict) -> None:
    """检查 LLM 服务是否可达、配置的模型是否可用。"""
    llm = cfg["llm"]
    is_ollama = llm["provider"] == "ollama"
    if is_ollama:
        url = llm["config"]["ollama_base_url"].rstrip("/") + "/api/tags"
    else:  # openai 兼容（GLM / DeepSeek 等）
        base = llm["config"].get("openai_base_url")
        if not base:
            fail("llm.config 里没有 openai_base_url：本方案统一写 provider=openai + openai_base_url（见 README 3.1）。")
        url = base.rstrip("/") + "/models"
    raw_key = str(llm["config"].get("api_key") or "")
    key = raw_key.strip()
    if not is_ollama:
        if os.environ.get("OPENROUTER_API_KEY"):
            fail("环境里设置了 OPENROUTER_API_KEY：mem0 会因此改走 OpenRouter、忽略配置里的地址和 key。请删掉该环境变量后重跑。")
        # 非 ASCII 的 key 生成不了合法的 Authorization 头（标准库按 Latin-1 编码），提前拦下，免得报成"不可达"
        if not key or key.startswith("<") or not key.isascii():
            fail(
                "llm.config.api_key 不可用（为空、仍是样例占位符，或含非 ASCII 字符）："
                "请填入对应平台的真实 API Key；无鉴权的服务可填任意非空、纯 ASCII 且不以 < 开头的值。"
            )
        if key != raw_key:
            print("[警告] api_key 首尾有空白，预检已自动去除；服务器进程不会去除，请改配置文件。")
    # Ollama 不需要鉴权头
    headers = {} if is_ollama else {"Authorization": f"Bearer {key}"}
    req = urllib.request.Request(url, headers=headers)
    # 本机回环地址强制直连，不走代理（避免代理工具劫持 localhost 请求导致误报）；
    # 云端地址沿用环境/系统代理设置，与 mem0 实际发请求时（openai SDK）的行为一致。
    is_loopback = (urlsplit(url).hostname or "").lower() in ("localhost", "127.0.0.1", "::1")
    if is_loopback:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    else:
        opener = urllib.request.build_opener()
    try:
        with opener.open(req, timeout=5 if is_loopback else 10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        hint = {
            401: "检查 llm.config.api_key 是否已填写且有效",
            403: "检查 llm.config.api_key 的权限与账号额度",
            404: "检查 llm.config 里的服务地址是否正确",
        }.get(e.code, "")
        fail(f"LLM 服务返回错误 ({url}): HTTP {e.code}" + (f"\n请{hint}。" if hint else ""))
    except Exception as e:
        fail(
            f"LLM 服务不可达 ({url}): {e}\n"
            "请先确认 Ollama 已启动，或 openai_base_url 指向的服务可达（网络受限时检查代理设置）。"
        )

    if not isinstance(data, dict):
        fail(f"LLM 服务返回的不是 JSON 对象 ({url})：请检查 llm.config 里的服务地址是否正确。")

    # ollama /api/tags 返回 {"models": [...]}，openai /models 返回 {"data": [...]}
    models = [
        m.get("name") or m.get("id")
        for m in data.get("data") or data.get("models") or []
    ]
    print(f"[预检] LLM 服务可访问: {url}")
    print(f"[预检] 可用模型: {models}")
    want = llm["config"]["model"]
    if models and want not in models:
        print(f"[警告] 配置的模型 {want!r} 不在服务端模型列表中，请先拉取/配置")


def main() -> None:
    print(f"[预检] mem0ai 版本: {importlib.metadata.version('mem0ai')}")
    cfg = load_config()
    preflight(cfg)

    # 防御性建目录：db\ 被删除后无需手工重建
    Path(cfg["vector_store"]["config"]["path"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["history_db_path"]).parent.mkdir(parents=True, exist_ok=True)

    m = Memory.from_config(cfg)

    print("\n[1/5] add：写入测试记忆（首次运行需下载/加载 embedding 模型，较慢）...")
    r1 = m.add("测试记忆：用户正在验证 mem0 本地部署链路。", user_id=USER)
    print(json.dumps(r1, ensure_ascii=False, indent=2))
    if not isinstance(r1, dict) or not r1.get("results"):
        fail("add 未产生任何记忆（检查 LLM 抽取是否正常，模型或接口是否支持 JSON 输出模式）")

    print("\n[2/5] search：语义检索...")
    r2 = m.search("本地部署验证", filters={"user_id": USER}, top_k=3)
    print(json.dumps(r2, ensure_ascii=False, indent=2))
    if not isinstance(r2, dict) or not r2.get("results"):
        fail("search 零命中（embedding 或向量库异常）")

    print("\n[3/5] get_all：列出全部记忆...")
    r3 = m.get_all(filters={"user_id": USER}, top_k=100)
    print(json.dumps(r3, ensure_ascii=False, indent=2))
    ids = [item["id"] for item in r3.get("results") or []]
    if not ids:
        fail("get_all 为空")

    print("\n[4/5] delete：清理本次测试记忆（保证脚本可重复运行）...")
    for mid in ids:
        m.delete(mid)

    print("\n[5/5] 复查：确认清理干净 + SQLite 历史文件存在...")
    r4 = m.get_all(filters={"user_id": USER}, top_k=100)
    if r4.get("results"):
        fail(f"delete 后仍有残留: {json.dumps(r4['results'], ensure_ascii=False)}")
    if not Path(cfg["history_db_path"]).exists():
        fail(f"历史数据库未生成: {cfg['history_db_path']}")
    print("清理干净，SQLite 历史文件已生成。")

    print("\n全部通过：LLM 抽取、embedding、ChromaDB 持久化、SQLite 历史均正常。")


if __name__ == "__main__":
    main()
