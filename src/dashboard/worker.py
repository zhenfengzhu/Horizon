"""Isolate MCP model clients, environment and console from the HTTP process."""

import asyncio
import sys
from pathlib import Path

from ..mcp import server


async def main(action, run_id=None):
    tools = {
        "validate_config": server.hz_validate_config,
        "run_pipeline": server.hz_run_pipeline,
        "fetch_items": server.hz_fetch_items,
        "score_items": server.hz_score_items,
        "filter_items": server.hz_filter_items,
        "enrich_items": server.hz_enrich_items,
        "generate_summary": server.hz_generate_summary,
    }
    args = {
        "horizon_path": str(Path.cwd()),
        "config_path": str(Path("data/config.json").resolve()),
    }
    if run_id:
        args["run_id"] = run_id
    response = await tools[action](**args)
    if not response["ok"]:
        print("MCP 任务失败", response["error"]["code"])
        return 1
    result = response["data"]
    if result.get("missing_env") or result.get("valid") is False:
        print("配置校验失败，请检查信息源和密钥")
        return 1
    print("处理完成", result.get("run_id", ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(*sys.argv[1:])))
