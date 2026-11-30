"""从事件日志重算当天指标，供 API / PDF 报告 / 工具共用。"""

from __future__ import annotations

from datetime import datetime


def compute_metrics(sim, store, day: str | None = None) -> dict:
    now = sim.t_virtual
    day_str = day or now.date().isoformat()
    try:
        day_date = datetime.fromisoformat(day_str).date()
    except ValueError as exc:
        raise ValueError(f"day 格式错误: {day_str}") from exc

    events = [e for e in store.since(0, 100000) if e.t_virtual[:10] == day_str]
    started = [e for e in events if e.type == "session.started"]
    completed = [e for e in events if e.type == "session.completed"]
    aborted = [e for e in events if e.type == "session.aborted"]
    requested = [e for e in events if e.type == "session.requested"]
    snaps = [e for e in events if e.type == "state.snapshot"]
    raised = [e for e in events if e.type == "anomaly.raised"]

    waits = [float(e.payload.get("wait_s", 0)) for e in started]
    charges = [
        float(e.payload.get("charge_duration_s") or e.payload.get("duration_s") or 0)
        for e in completed
    ]
    delays = [
        float(e.payload.get("delay_s") or 0)
        for e in completed if "delay_s" in e.payload
    ]
    max_queue = max((int(e.payload.get("queue", 0)) for e in snaps), default=0)

    # 利用率按时长口径：当天所有完成会话的充电秒数 /（桩数 × 当天已过秒数）
    day_start = datetime.combine(day_date, datetime.min.time(), tzinfo=now.tzinfo)
    elapsed = max(1.0, (now - day_start).total_seconds()) if day_date == now.date() else 86400.0
    charge_seconds = sum(charges)
    utilization = min(1.0, charge_seconds / (max(1, len(sim.chargers)) * elapsed))

    current_day = day_date == now.date()
    counters = sim.counters if current_day else None
    energy = counters.ev_energy_today if counters else sum(
        float(e.payload.get("energy_kwh", 0)) for e in completed
    )
    pv_energy = counters.pv_energy_today if counters else 0.0
    cost = counters.cost_today if counters else 0.0
    peak = counters.peak_demand if counters else max(
        (float(e.payload.get("grid", 0)) for e in snaps), default=0.0
    )

    insertions = [e for e in requested if e.payload.get("inserted")]
    inserted_started = [
        e for e in started
        if e.payload.get("inserted") or e.payload.get("priority")
    ]
    inserted_waits = [float(e.payload.get("wait_s", 0)) for e in inserted_started]

    day_index = (day_date - sim.horizon_start.date()).days + 1
    return {
        "day": day_str,
        "day_index": day_index,
        "horizon_days": sim.horizon_days,
        "t_virtual": now.isoformat(timespec="seconds"),
        "ended": sim.ended,
        "sessions_started": len(started),
        "sessions_completed": len(completed),
        "sessions_aborted": len(aborted),
        "sessions_active": len(sim.sessions),
        "completion_rate": round(len(completed) / len(started), 4) if started else 0.0,
        "avg_wait_s": round(sum(waits) / len(waits), 1) if waits else 0.0,
        "avg_charge_s": round(sum(charges) / len(charges), 1) if charges else 0.0,
        "avg_delay_s": round(sum(delays) / len(delays), 1) if delays else 0.0,
        "max_queue": max_queue,
        "queue_now": len(sim.queue),
        "utilization": round(utilization, 4),
        "anomalies_raised": len(raised),
        "anomalies_active": len(sim.anomalies.active),
        "insertions": len(insertions),
        "inserted_avg_wait_s": (
            round(sum(inserted_waits) / len(inserted_waits), 1)
            if inserted_waits else 0.0
        ),
        "ev_energy_kwh": round(float(energy), 3),
        "pv_energy_kwh": round(float(pv_energy), 3),
        "cost_yuan": round(float(cost), 2),
        "peak_demand_kw": round(float(peak), 1),
        "bess_soc": round(sim.bess.soc, 4),
        "peak_events": len([e for e in events if e.type == "kernel.error"]),
    }
