"""离线跑一段仿真，打印事件流摘要。

用法：
    cd backend
    python -m app.kernel.demo --hours 24
    python -m app.kernel.demo --hours 24 --seed 7 --show 8
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import datetime

from ..config import KERNEL, SIM_SEED, SIM_START
from .simulator import Simulator
from .store import EventStore


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=24.0)
    ap.add_argument("--seed", type=int, default=SIM_SEED)
    ap.add_argument("--show", type=int, default=10, help="打印最近几条异常事件")
    ap.add_argument("--start", default=SIM_START)
    args = ap.parse_args()

    store = EventStore(":memory:")
    sim = Simulator(store, seed=args.seed, start=datetime.fromisoformat(args.start))
    sim.run_for(args.hours)

    stats = store.stats()
    events = store.since(0, 10**9)
    types = Counter(e.type for e in events)
    anomalies = [e for e in events if e.type.startswith("anomaly.")]
    snapshots = [e for e in events if e.type == "state.snapshot"]
    max_queue = max((int(e.payload.get("queue", 0)) for e in snapshots), default=0)

    print("=" * 64)
    print(f"PVSC-Agent kernel  |  {args.hours:g} h  |  seed={args.seed}")
    print("=" * 64)
    print(f"虚拟时间      {sim.t_virtual.isoformat(timespec='seconds')}")
    print(f"事件总数      {stats['total']}")
    print(f"本次累计      到达 {sim.totals.arrivals} / 接受 {sim.totals.accepted} / 拒绝 {sim.totals.rejected}")
    print(f"              完成 {sim.totals.completed} / 中止 {sim.totals.aborted}")
    print(f"当日         到达 {sim.counters.arrivals} / 完成 {sim.counters.completed}")
    print(f"最大排队      {max_queue}（上限 {KERNEL['queue_capacity']}）")
    print(f"异常条数      {len(anomalies)}（raise+clear）")
    print(f"充电量        {sim.totals.ev_energy_today:.1f} kWh")
    print(f"光伏量        {sim.totals.pv_energy_today:.1f} kWh")
    print(f"累计电费      {sim.totals.cost_today:.2f} 元")
    print(f"关口峰值      {sim.totals.peak_demand:.1f} kW")
    print("-" * 64)
    print("事件类型 Top:")
    for t, n in types.most_common(8):
        print(f"  {t:<24} {n}")
    print("-" * 64)
    print("异常样本:")
    for e in anomalies[-args.show:]:
        print(f"  {e.t_virtual}  {e.type:<16} {e.subject:<8} {e.payload}")
    store.close()


if __name__ == "__main__":
    main()
