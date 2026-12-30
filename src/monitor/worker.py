"""Run a single approved dashboard monitoring task."""

import asyncio
from pathlib import Path
import sys
import os
import httpx
from dotenv import load_dotenv
from filelock import FileLock

from ..ai.client import create_ai_client
from ..models import Config, configured_models
from .actions import quote, run_one
from .archive import weekly
from .config import Budget, MonitorConfig


async def run(data, mode, day, uid=""):
    cfg = MonitorConfig.load(data)
    plan = quote(data, day, mode, uid, cfg)
    if mode == "weekly":
        print("已生成本地周报", weekly(data, day).name)
        return 0
    load_dotenv(data.parent / ".env", encoding="utf-8-sig")
    editor = None
    if mode != "growth":
        ai = Config.model_validate_json(
            (data / "config.socialdatax.json").read_bytes()
        ).ai
        if any(not os.getenv(m.api_key_env, "").strip() for m in configured_models(ai)):
            raise ValueError("请先配置模型密钥")
        editor = create_ai_client(ai)
    budget = Budget(cfg.budget)
    rounds = cfg.rounds if mode == "growth" else 1
    failed = 0
    print(f"已选 {len(plan['items'])} 条，预计最多 {plan['cost']} 积分")
    stop = data / "monitor" / "stop"
    async with httpx.AsyncClient() as client:
        for n in range(rounds):
            if n:
                print(f"等待 {cfg.interval} 分钟进行下一轮采样")
                for _ in range(cfg.interval * 60):
                    if stop.exists():
                        break
                    await asyncio.sleep(1)
            print(f"第 {n + 1}/{rounds} 轮")
            for i, item in enumerate(plan["items"], 1):
                if mode == "growth" and stop.exists():
                    print("已停止采样，保留已完成的数据")
                    return 2
                try:
                    await run_one(data, day, mode, item, cfg, client, editor, budget)
                    print(f"第 {i} 条已完成，累计预留 {budget.used} 积分")
                except Exception as exc:
                    failed += 1
                    # Provider exceptions can contain credentials, prompts or raw responses.
                    reason = (
                        str(exc)
                        if type(exc) is ValueError
                        and str(exc).startswith(
                            (
                                "时长",
                                "转写",
                                "视频无",
                                "请在 .env",
                                "没有有效",
                                "SocialDataX 业务错误",
                            )
                        )
                        else type(exc).__name__
                    )
                    print(f"第 {i} 条未完成（{reason}），其余结果保留")
    print(f"本次累计预留 {budget.used} 积分，实际扣费以平台为准，未完成 {failed} 条")
    return int(bool(failed))


if __name__ == "__main__":
    try:
        root = Path("data")
        (root / "monitor").mkdir(exist_ok=True)
        with FileLock(root / "monitor" / "worker.lock", timeout=0):
            sys.exit(asyncio.run(run(root, *sys.argv[1:])))
    except Exception as exc:
        print(
            str(exc)
            if type(exc) is ValueError
            and str(exc).startswith(("请", "预计", "所选", "这七天"))
            else f"任务无法启动（{type(exc).__name__}），请检查本地配置"
        )
        sys.exit(1)
