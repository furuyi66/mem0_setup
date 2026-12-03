"""mem0 MCP 服务器工具层直调测试（不经 stdio，直接调用 4 个工具函数）。

用法（先激活 venv，且 scripts/test_mem0.py 已跑通）:
    python scripts/test_mcp_tools.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mem0_mcp_server as server  # noqa: E402

USER = "smoke_test"


def fail(msg: str) -> None:
    sys.exit(f"[失败] {msg}")


def main() -> None:
    r1 = json.loads(server.save_memory("工具层测试：MCP 工具封装可正常读写。", user_id=USER))
    print("save_memory:", json.dumps(r1, ensure_ascii=False))
    if not r1.get("results"):
        fail("save_memory 无结果")

    r2 = json.loads(server.search_memory("工具封装", user_id=USER))
    print("search_memory:", json.dumps(r2, ensure_ascii=False))
    if not r2.get("results"):
        fail("search_memory 零命中")

    r3 = json.loads(server.get_all_memories(user_id=USER))
    print("get_all_memories:", json.dumps(r3, ensure_ascii=False))
    ids = [i["id"] for i in r3.get("results") or []]
    if not ids:
        fail("get_all_memories 为空")

    for mid in ids:
        print("delete_memory:", server.delete_memory(mid))

    r4 = json.loads(server.get_all_memories(user_id=USER))
    if r4.get("results"):
        fail(f"delete 后仍有残留: {json.dumps(r4['results'], ensure_ascii=False)}")

    print("\nMCP 工具层 4 个工具全部正常。")


if __name__ == "__main__":
    main()
