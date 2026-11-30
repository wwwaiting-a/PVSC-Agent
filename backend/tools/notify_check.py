"""联调真实消息/电话，不走 Web 服务。

用法：
    cd backend
    python tools/notify_check.py --dingtalk
    python tools/notify_check.py --call --to +86138...
    python tools/notify_check.py --dingtalk --call

会读取项目根 .env；只打印状态，不打印任何密钥。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.kernel.simulator import Simulator  # noqa: E402
from app.kernel.store import EventStore  # noqa: E402
from app.tools.providers import NotificationProvider  # noqa: E402


async def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--dingtalk", action="store_true", help="发一条钉钉测试消息")
    ap.add_argument("--call", action="store_true", help="拨一通测试电话")
    ap.add_argument("--to", default="", help="被叫号码；默认 OPS_PHONE")
    ap.add_argument("--message", default="PVSC-Agent 测试告警：储能电芯过温，请立即处理。")
    args = ap.parse_args()

    store = EventStore(":memory:")
    sim = Simulator(store)
    provider = NotificationProvider(sim)

    print("=" * 60)
    print("PVSC-Agent notify check")
    print("=" * 60)
    print(f"dingtalk configured : {provider.dingtalk_configured}")
    print(f"voice provider      : {provider.voice_provider}")
    print(f"voice configured    : {provider.voice_configured}")
    print(f"generic maintenance : {bool(provider.maintenance_url)}")
    print(f"generic phone       : {bool(provider.phone_url)}")

    if not args.dingtalk and not args.call:
        print("\n没有指定动作；加 --dingtalk 或 --call。")
        return

    if args.dingtalk:
        res = await provider.notify_maintenance(
            severity="warning", title="PVSC-Agent 联调",
            detail=args.message, device="BESS-01", anomaly_id="test",
        )
        print("\n[dingtalk]")
        print(f"  channel   {res['channel']} / {res.get('provider')}")
        print(f"  status    {res['status']}  simulated={res['simulated']}")
        print(f"  ticket    {res['ticket_id']}")
        if res.get("error"):
            print(f"  error     {res['error']}")

    if args.call:
        to = args.to or os.getenv("OPS_PHONE", "").strip()
        if not to:
            print("\n[call] 没有号码：用 --to 或 .env 的 OPS_PHONE")
        else:
            res = await provider.place_call(
                to=to, message=args.message, urgency="high",
                device="BESS-01", anomaly_id="test",
            )
            print("\n[call]")
            print(f"  provider  {res.get('provider')}")
            print(f"  status    {res['status']}  simulated={res['simulated']}")
            print(f"  call_id   {res['call_id']}")
            print(f"  to        {res['to']}")
            if res.get("error"):
                print(f"  error     {res['error']}")

    store.close()


if __name__ == "__main__":
    asyncio.run(main())
