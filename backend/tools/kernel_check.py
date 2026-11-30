"""内核自检：事件流完整性 + 到达控制 + 异常生命周期 + 可复现性。

用法：
    cd backend
    python tools/kernel_check.py

不依赖 pytest；失败会打印 FAIL 并以非零码退出。
"""

from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import ANOMALY_SPECS, KERNEL, SIM_SEED  # noqa: E402
from app.kernel.events import EVENT_TYPES  # noqa: E402
from app.kernel.simulator import Simulator  # noqa: E402
from app.kernel.store import EventStore  # noqa: E402

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   {detail}" if detail and not ok else ""))
    if not ok:
        FAILS.append(f"{name}: {detail}")


def run(days: float, seed: int = SIM_SEED, **kwargs) -> tuple[EventStore, Simulator, list]:
    store = EventStore(":memory:")
    start = datetime(2026, 11, 10, 0, 0, tzinfo=datetime.now().astimezone().tzinfo)
    sim = Simulator(store, seed=seed, start=start, **kwargs)
    sim.run_for(days * 24)
    events = store.since(0, 10**9)
    return store, sim, events


def sig(events: list) -> str:
    h = hashlib.sha256()
    for e in events:
        if e.type == "clock.paused":
            continue
        h.update(json.dumps([e.t_virtual, e.type, e.subject, e.payload],
                            ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return h.hexdigest()


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    print("=" * 64)
    print("PVSC-Agent kernel check")
    print("=" * 64)

    store, sim, events = run(7)
    print(f"\n[1] 事件流完整性（{len(events)} 条 / 7 天）")
    seqs = [e.seq for e in events]
    check("seq 严格递增", all(b > a for a, b in zip(seqs, seqs[1:])), "存在非递增 seq")
    check("seq 无重复", len(seqs) == len(set(seqs)), "存在重复 seq")
    check("事件类型均已注册", all(e.type in EVENT_TYPES for e in events))
    check("无 kernel.error", sum(1 for e in events if e.type == "kernel.error") == 0)
    times = [e.t_virtual for e in events]
    check("t_virtual 非递减", all(b >= a for a, b in zip(times, times[1:])))
    horizon_events = [e for e in events if e.type == "kernel.horizon_reached"]
    check("7 日窗口只收口一次", len(horizon_events) == 1, f"count={len(horizon_events)}")
    check("到期后自动暂停", sim.ended and sim.paused)
    check("停在时间窗终点", sim.t_virtual == sim.horizon_end,
          f"{sim.t_virtual.isoformat()} vs {sim.horizon_end.isoformat()}")

    print("\n[2] 车辆到达控制")
    attempts = [e for e in events if e.type in ("session.requested", "session.rejected")]
    by_day = Counter(e.t_virtual[:10] for e in attempts)
    daily = [by_day[d] for d in sorted(by_day)]
    check("每天都有到达", all(v > 0 for v in daily), str(by_day))
    check("单日到达在 70~180 辆", all(70 <= v <= 180 for v in daily),
          str(sorted(by_day.items())))
    check("单日到达不是均匀得离谱", max(daily) - min(daily) >= 8,
          f"min={min(daily)} max={max(daily)}")

    stamps = sorted(datetime.fromisoformat(e.t_virtual) for e in attempts)
    max_10 = 0
    j = 0
    for i, t in enumerate(stamps):
        while stamps[j] < t - timedelta(minutes=10):
            j += 1
        max_10 = max(max_10, i - j + 1)
    check("任意 10 分钟 <= 8 辆", max_10 <= int(KERNEL["max_arrivals_10min"]), f"max={max_10}")
    check("单小时 <= 24 辆", sim.arrivals.peak_hour_attempts <= int(KERNEL["max_arrivals_hour"]),
          f"peak={sim.arrivals.peak_hour_attempts}")

    snapshots = [e for e in events if e.type == "state.snapshot"]
    max_queue = max((int(e.payload.get("queue", 0)) for e in snapshots), default=0)
    check("排队不超过容量", max_queue <= int(KERNEL["queue_capacity"]), f"max={max_queue}")
    check("队列被真正使用过", max_queue >= 1, f"max={max_queue}")

    print("\n[3] 异常事件生命周期")
    raised = {}
    cleared = {}
    for e in events:
        if e.type == "anomaly.raised":
            raised[e.payload["anomaly_id"]] = e
        elif e.type == "anomaly.cleared":
            cleared[e.payload["anomaly_id"]] = e
    check("异常不是零", len(raised) >= 7 * 3, f"raised={len(raised)}")
    check("每日异常不超过 15 条", len(raised) <= 7 * 15, f"raised={len(raised)}")
    missing = [i for i in raised if i not in cleared]
    check("绝大多数异常已恢复", len(missing) <= int(KERNEL["anomaly_max_active"]),
          f"未恢复={missing}")
    bad_duration = []
    for i, e in raised.items():
        spec = ANOMALY_SPECS[e.payload["kind"]]
        lo, hi = spec["duration"]
        if not (lo <= e.payload["duration_s"] <= hi):
            bad_duration.append((i, e.payload["duration_s"]))
    check("异常时长在配置区间", not bad_duration, str(bad_duration[:3]))
    check("异常类型不止一种", len({e.payload["kind"] for e in raised.values()}) >= 2)

    intervals = []
    for e in raised.values():
        a = datetime.fromisoformat(e.payload["until"])
        b = datetime.fromisoformat(e.t_virtual)
        intervals.append((b, a))
    points: list[tuple[datetime, int]] = []
    for start, end in intervals:
        points.append((start, 1))
        points.append((end, -1))
    points.sort()
    active = 0
    peak_active = 0
    for _, delta in points:
        active += delta
        peak_active = max(peak_active, active)
    check("同时异常 <= 2", peak_active <= int(KERNEL["anomaly_max_active"]), f"peak={peak_active}")

    print("\n[4] 会话生命周期")
    started = [e for e in events if e.type == "session.started"]
    plugged = [e for e in events if e.type == "session.plugged"]
    completed = [e for e in events if e.type == "session.completed"]
    aborted = [e for e in events if e.type == "session.aborted"]
    ended = [e for e in events if e.type == "session.ended"]
    check("每辆车都插过枪", len(plugged) >= len(started) - 2, f"{len(plugged)}/{len(started)}")
    active_now = len(started) - len(completed) - len(aborted)
    check("会话终态可解释", 0 <= active_now <= 6, f"active={active_now}")
    check("已结束会话有离场事件", len(ended) >= len(completed) - 6, f"{len(ended)}/{len(completed)}")
    check("完成会话有电量", all(float(e.payload["energy_kwh"]) > 0 for e in completed))
    check("完成会话 SOC 达标", all(float(e.payload["soc_end"]) >= 0.79 for e in completed))

    print("\n[5] 可复现性")
    _, _, events_a = run(2, SIM_SEED)
    _, _, events_b = run(2, SIM_SEED)
    check("同种子事件流完全一致", sig(events_a) == sig(events_b),
          f"{sig(events_a)[:12]} != {sig(events_b)[:12]}")
    _, _, events_c = run(2, SIM_SEED + 1)
    check("换种子事件流不同", sig(events_a) != sig(events_c))

    print("\n[6] 压力下的到达护栏")
    _, sim_s, events_s = run(1, SIM_SEED, arrival_scale=6.0, queue_capacity=4)
    rejected = [e for e in events_s if e.type == "session.rejected"]
    check("压力下出现排队拒绝", len(rejected) > 0, f"rejected={len(rejected)}")
    check("压力参数已生效", sim_s.queue_cap == 4 and abs(sim_s.arrivals.scale - 6.0) < 1e-9)
    snaps_s = [e for e in events_s if e.type == "state.snapshot"]
    max_q_s = max((int(e.payload.get("queue", 0)) for e in snaps_s), default=0)
    check("压力下队列仍受控", max_q_s <= sim_s.queue_cap, f"max={max_q_s}")
    check("压力下仍无内核错误",
          sum(1 for e in events_s if e.type == "kernel.error") == 0)

    print("\n[7] 统计")
    print(f"  事件总数        {len(events)}")
    print(f"  到达尝试        {sim.totals.arrivals}")
    print(f"  接受 / 拒绝     {sim.totals.accepted} / {sim.totals.rejected}")
    print(f"  完成 / 中止     {sim.totals.completed} / {sim.totals.aborted}")
    print(f"  单日到达        {dict(sorted(by_day.items()))}")
    print(f"  最大排队        {max_queue}")
    print(f"  10 分钟峰值     {max_10}")
    print(f"  异常 raise      {len(raised)}")
    print(f"  充电量          {sim.totals.ev_energy_today:.1f} kWh")
    print(f"  电费            {sim.totals.cost_today:.2f} 元")
    print(f"  峰值            {sim.totals.peak_demand:.1f} kW")

    print("\n" + "-" * 64)
    if FAILS:
        print(f"RESULT: FAIL ({len(FAILS)})")
        for f in FAILS:
            print("  -", f)
        sys.exit(1)
    print("RESULT: ALL PASS")
    store.close()


if __name__ == "__main__":
    main()
