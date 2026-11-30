"""命令行跑一次 Agent 会话。

用法：
    cd backend
    python -m app.harness.cli --prompt "请检查当前运行状态"
    python -m app.harness.cli --prompt "储能过温时怎么处理" --auto-approve
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from ..commands import CommandExecutor
from ..config import AGENT
from ..kernel.simulator import Simulator
from ..kernel.store import EventStore
from ..tools import NotificationProvider, ToolRegistry, TwinTools
from .loop import AgentHarness
from .model import DeepSeekAdapter, PolicyModel


async def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", default="请检查当前运行状态，发现风险时给出处置建议。")
    ap.add_argument("--minutes", type=float, default=0.0,
                    help="先跑多少虚拟分钟，让站里有点状态")
    ap.add_argument("--auto-approve", action="store_true")
    ap.add_argument("--deepseek", action="store_true",
                    help="强制使用 DeepSeek（需要 DEEPSEEK_API_KEY）")
    args = ap.parse_args()

    store = EventStore(":memory:")
    sim = Simulator(store)
    if args.minutes > 0:
        sim.run_for(args.minutes / 60.0)

    commands = CommandExecutor(sim)
    tools = ToolRegistry()
    TwinTools(sim, store, commands, NotificationProvider(sim)).register(tools)

    policy = PolicyModel(sim)
    model = DeepSeekAdapter() if args.deepseek else policy
    harness = AgentHarness(sim, store, tools, model, fallback=policy)
    result = await harness.run(args.prompt, auto_approve=args.auto_approve)

    print("=" * 64)
    print(f"session {result['id']}  status={result['status']}  model={result['model']}")
    print("-" * 64)
    for step in result["steps"]:
        if step.get("phase") == "tool":
            print(f"  tool  {step['tool']:<22} ok={step['ok']}  {step.get('ms')} ms")
        elif step.get("phase") == "model":
            print(f"  model {step['model']} -> {[c['name'] for c in step['tool_calls']]}")
    print("-" * 64)
    print(result.get("final") or result.get("error") or "(no final)")
    print("=" * 64)
    store.close()


if __name__ == "__main__":
    asyncio.run(main())
