"""Live check for the optional decision provider (Jev / OpenRouter).

Offline:
    python tools/decision_check.py

Live (uses the configured key, sends one synthetic state):
    python tools/decision_check.py --live

The script never prints the API key.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.harness.jev import JevClient, JevError  # noqa: E402


async def run(live: bool) -> int:
    client = JevClient()
    status = client.status()
    print("provider:", status["base_url"])
    print("model   :", status["model"])
    print("enabled :", status["enabled"])
    print("available:", status["available"])
    print("timeout :", status["timeout_s"], "s")
    if not status["available"]:
        print("\n未配置：设置 JEV_ENABLED=1，并提供 OPENROUTER_API_KEY 或 TYPESAFE_API_KEY。")
        return 0
    if not live:
        print("\n配置看起来可用；加 --live 发出一次合成决策请求。")
        return 0

    state = json.dumps({
        "t_virtual": "2026-11-10T08:30:00+08:00",
        "anomaly": {
            "id": "check_0001",
            "kind": "bess.over_temp",
            "subject": "BESS-01",
            "severity": "critical",
            "detail": "储能电芯温度 42℃，超过 40℃ 阈值",
        },
        "station": {"load_rate": 0.53, "p_grid": 403.0, "pv_p": 77.0},
        "bess": {"soc": 0.81, "p": -60.0, "t_cell": 42.0},
        "ev": {"queue": 4, "active": 5},
    }, ensure_ascii=False)

    try:
        decision = await client.decide(
            state,
            kind="bess.over_temp",
            strategies=["derate_bess", "notify_only", "monitor"],
        )
    except JevError as exc:
        print("\nFAIL:", exc)
        return 1

    print("\nOK:", json.dumps(decision.to_dict(), ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="send one synthetic request")
    args = ap.parse_args()
    return asyncio.run(run(args.live))


if __name__ == "__main__":
    sys.exit(main())
