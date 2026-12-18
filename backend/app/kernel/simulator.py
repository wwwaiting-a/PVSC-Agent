"""孪生内核：虚拟时钟 + 车辆到达 + 充电会话 + 储能 + 异常 + 事件流。

一次 step 的顺序固定：
    推进时钟 -> 环境 -> 异常(raise/clear) -> 到达 -> 派桩
    -> 充电 -> 储能 -> 功率平衡 -> 快照 -> 事务提交 -> 发布事件

关键约定：
* 一个 step = 一个 SQLite 事务；提交成功后才把事件推给订阅者。
* 任何一步抛异常：回滚、写一条 kernel.error、再抛出，由 runner 记录。
* 世界状态只在这里改；事件是它的持久化投影。
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from ..config import (ARRIVAL_SCALE, ASSIGN_INTERVAL_S, CLEARING_S, EXPORT_PRICE,
                      KERNEL, PLUG_DELAY_S, SIM_SEED, SIM_START, STATION,
                      TRANSFORMER_KW, VEHICLES, charge_curve, tariff_at)
from .anomalies import Anomaly, AnomalyEngine
from .arrivals import ArrivalModel
from .events import Event
from .random import RandomStreams
from .state import Bess, Charger, Session, StationCounters, Vehicle

def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


class Simulator:
    def __init__(self, store, bus=None, *, seed: int = SIM_SEED,
                 start: datetime | None = None, speed: float = 60.0,
                 arrival_scale: float | None = None,
                 queue_capacity: int | None = None) -> None:
        self.store = store
        self.bus = bus
        self.rngs = RandomStreams(seed)
        self.t_virtual = start or datetime.fromisoformat(SIM_START)
        self.speed = speed
        self.paused = False
        # 仿真时间窗：到点自动暂停；重启由新的 Simulator 从 SIM_START 开始
        self.horizon_days = max(0.1, float(KERNEL.get("horizon_days", 7)))
        self.horizon_start = self.t_virtual
        self.horizon_end = self.horizon_start + timedelta(days=self.horizon_days)
        self.ended = False
        self.mode = "measured"
        self.queue_cap = int(queue_capacity or KERNEL["queue_capacity"])

        self.arrivals = ArrivalModel(
            self.rngs.arrivals,
            scale=ARRIVAL_SCALE if arrival_scale is None else float(arrival_scale),
        )
        self.anomalies = AnomalyEngine(self.rngs.anomaly)

        self.chargers: list[Charger] = [
            Charger(
                id=f"DC-{i + 1:02d}",
                name=f"{i + 1} 号桩",
                rated_kw=STATION["charger_kw"],
                pos_x=-10.0 + i * 5.0,
                pos_z=2.2,
            )
            for i in range(STATION["charger_count"])
        ]
        self.queue: list[Vehicle] = []
        self.sessions: dict[str, Session] = {}
        self.bess = Bess()
        self.counters = StationCounters()      # 当日
        self.totals = StationCounters()        # 本次运行累计

        self.pv_p = 0.0
        self.pv_irr = 0.0
        self.pv_tmod = 18.0
        self.ambient = 14.0
        self.p_grid = 0.0
        self.load_rate = 0.0
        self._derate = 1.0
        self._grid_alarm = False
        self.detector = None  # DetectionService 在运行时注入；只用于读取检测结果

        self._pv_factor = 1.0
        self._ev_factor = 1.0
        self._bess_factor = 1.0

        self._pending: list[Event] = []
        self._in_tx = False
        self._next_assign_at = self.t_virtual
        self._session_seq = 0
        self._vehicle_seq = 0

        self.last_snapshot_at = self.t_virtual - timedelta(seconds=KERNEL["snapshot_s"])
        self.day_key = self.t_virtual.date()
        self.last_dt = 0.0

    # ------------------------------------------------------------------
    # 事务 / 事件
    # ------------------------------------------------------------------
    def _emit(self, type_: str, subject: str, payload: dict) -> Event:
        ev = self.store.append(_iso(self.t_virtual), type_, subject, payload, self.mode)
        self._pending.append(ev)
        return ev

    def _publish(self) -> None:
        if self.bus is not None:
            for ev in self._pending:
                self.bus.publish({"kind": "event", "data": ev.to_dict()})
        self._pending.clear()

    def record_events(self, entries: list[tuple[str, str, dict]]) -> list[Event]:
        """在 step 之外写一批事件（命令/Agent/通知用），一个事务。"""
        if self._in_tx:
            raise RuntimeError("record_events 不能在 step 事务中调用")
        self.store.begin()
        try:
            events = [self._emit(t, subject, payload) for t, subject, payload in entries]
            self.store.commit()
        except Exception:
            self.store.rollback()
            self._pending.clear()
            raise
        self._publish()
        return events

    def record_control(self, type_: str, payload: dict, subject: str = "SYS") -> Event:
        """控制类事件（速度/暂停）不在 step 内，单独开事务。"""
        return self.record_events([(type_, subject, payload)])[0]

    def inject_anomaly(self, kind: str, *, subject: str | None = None,
                       duration_s: int | None = None):
        """人工/场景注入一条异常：改状态 + 写 anomaly.raised，一个事务。"""
        if self._in_tx:
            raise RuntimeError("inject_anomaly 不能在 step 事务中调用")
        self.store.begin()
        self._in_tx = True
        anomaly = None
        try:
            anomaly = self.anomalies.force(
                kind, self.t_virtual, [c.id for c in self.chargers],
                subject=subject, duration_s=duration_s,
            )
            self._emit("anomaly.raised", anomaly.subject, anomaly.raised_payload())
            self._apply_anomaly(anomaly)
            self._sync_effects()
            self.store.commit()
        except Exception:
            self.store.rollback()
            self._pending.clear()
            self._in_tx = False
            raise
        self._in_tx = False
        self._publish()
        return anomaly

    def set_speed(self, speed: float) -> float:
        self.speed = max(1.0, min(900.0, float(speed)))
        self.record_control("clock.speed", {"speed": self.speed})
        return self.speed

    def insert_vehicle(self) -> Vehicle:
        """人工插单：创建一辆优先级车辆，插到队首并写事件。"""
        if self.ended:
            raise RuntimeError("simulation_horizon_reached")
        if len(self.queue) >= self.queue_cap:
            raise ValueError("queue_full")
        v = self._make_vehicle()
        v.priority = True
        self.store.begin()
        self._in_tx = True
        try:
            self.queue.insert(0, v)
            self._count("arrivals")
            self._count("accepted")
            self._emit("session.requested", "ST-01", {
                "vehicle_id": v.id,
                "plate": v.plate,
                "model": v.model_name,
                "model_code": v.model_code,
                "capacity_kwh": v.capacity_kwh,
                "soc_start": v.soc_start,
                "soc_target": v.soc_target,
                "queue_len": len(self.queue),
                "priority": True,
                "inserted": True,
            })
            self.store.commit()
        except Exception:
            self.store.rollback()
            if v in self.queue:
                self.queue.remove(v)
            self._pending.clear()
            self._in_tx = False
            raise
        self._in_tx = False
        self._publish()
        return v

    def set_paused(self, paused: bool) -> bool:
        # 到期后不允许“继续”，只能重启进程重新开始
        if self.ended:
            self.paused = True
            return True
        self.paused = bool(paused)
        self.record_control("clock.paused", {"paused": self.paused})
        return self.paused

    # ------------------------------------------------------------------
    # 主循环
    # ------------------------------------------------------------------
    def step(self, dt: float = KERNEL["tick_s"]) -> None:
        dt = float(dt)
        if dt <= 0 or self.ended:
            return
        remaining = (self.horizon_end - self.t_virtual).total_seconds()
        if remaining <= 0:
            self._hit_horizon()
            return
        dt = min(dt, remaining)
        self.last_dt = dt
        self.t_virtual += timedelta(seconds=dt)
        if self.t_virtual.date() != self.day_key:
            self._roll_day()

        self.store.begin()
        self._in_tx = True
        try:
            self._env()
            self._update_anomalies(dt)
            self._arrivals(dt)
            self._assign_queue()
            self._deliver(dt)
            self._dispatch_bess(dt)
            self._balance(dt)
            self._maybe_snapshot()
            self.store.commit()
        except Exception as exc:
            self.store.rollback()
            self._pending.clear()
            self._in_tx = False
            self._record_error(exc)
            raise
        self._in_tx = False
        self._publish()

        # 事件与事务提交后再收口，避免在 step 事务里嵌套写事务
        if self.t_virtual >= self.horizon_end:
            self._hit_horizon()

    def _hit_horizon(self) -> None:
        if self.ended:
            return
        self.t_virtual = self.horizon_end
        self.ended = True
        self.paused = True
        self.record_control("kernel.horizon_reached", {
            "days": self.horizon_days,
            "start": _iso(self.horizon_start),
            "end": _iso(self.horizon_end),
            "t_virtual": _iso(self.t_virtual),
            "reason": "simulation_horizon",
        })

    def _record_error(self, exc: Exception) -> None:
        try:
            self.store.begin()
            self._emit("kernel.error", "SYS", {
                "error": type(exc).__name__,
                "message": str(exc)[:300],
                "t_virtual": _iso(self.t_virtual),
            })
            self.store.commit()
            self._publish()
        except Exception:
            try:
                self.store.rollback()
            except Exception:
                pass
            self._pending.clear()

    def run_for(self, hours: float) -> None:
        end = self.t_virtual + timedelta(hours=float(hours))
        self.run_until(end)

    def run_until(self, end: datetime) -> None:
        while self.t_virtual < end and not self.ended:
            remaining = (end - self.t_virtual).total_seconds()
            horizon = (self.horizon_end - self.t_virtual).total_seconds()
            dt = min(float(KERNEL["tick_s"]), remaining, max(0.0, horizon))
            if dt <= 0:
                break
            self.step(dt)

    # ------------------------------------------------------------------
    # 环境
    # ------------------------------------------------------------------
    def _env(self) -> None:
        h = (self.t_virtual.hour + self.t_virtual.minute / 60.0
             + self.t_virtual.second / 3600.0)
        sunrise, sunset = 6.3, 17.7
        elev = (math.sin(math.pi * (h - sunrise) / (sunset - sunrise))
                if sunrise < h < sunset else 0.0)

        tt = self.t_virtual.timestamp() / 3600.0
        cloud = (0.82 + 0.10 * math.sin(tt * 0.7) + 0.06 * math.sin(tt * 2.3 + 1.2)
                 + 0.04 * math.sin(tt * 5.1 + 2.7))
        cloud = max(0.45, min(1.0, cloud))

        self.pv_irr = max(0.0, 1000.0 * elev * cloud)
        self.ambient = 12.0 + 5.0 * math.sin((h - 9.0) / 24.0 * 2 * math.pi)
        self.pv_tmod = self.ambient + self.pv_irr / 800.0 * 22.0
        derate = 1.0 + (-0.0038) * (self.pv_tmod - 25.0)
        self.pv_p = (max(0.0, STATION["pv_kwp"] * self.pv_irr / 1000.0 * derate * 0.985)
                     * self._pv_factor)

    # ------------------------------------------------------------------
    # 异常
    # ------------------------------------------------------------------
    def _update_anomalies(self, dt: float) -> None:
        raised, cleared = self.anomalies.update(
            self.t_virtual, dt, [c.id for c in self.chargers]
        )
        for a in raised:
            self._emit("anomaly.raised", a.subject, a.raised_payload())
            self._apply_anomaly(a)
        for a in cleared:
            self._restore_anomaly(a)
            self._emit("anomaly.cleared", a.subject, a.cleared_payload())

        eff = self.anomalies.effects()
        self._sync_effects(eff)

    def _sync_effects(self, eff: dict | None = None) -> None:
        eff = eff or self.anomalies.effects()
        self._pv_factor = float(eff["pv_factor"])
        self._bess_factor = float(eff["bess_factor"])
        self._ev_factor = float(eff["ev_factor"])
        self._grid_alarm = any(a.kind == "grid.overload" for a in self.anomalies.active)

        faulted = eff["faulted_chargers"]
        for ch in self.chargers:
            if ch.id in faulted and ch.state != "fault":
                ch.state = "fault"
                ch.p = 0.0
                ch.fault_id = next(
                    (a.id for a in self.anomalies.active
                     if a.kind == "charger.fault" and a.subject == ch.id), ch.fault_id
                )
            elif ch.id not in faulted and ch.state == "fault" and ch.fault_id is None:
                ch.state = "idle"

    def _apply_anomaly(self, a: Anomaly) -> None:
        if a.kind == "charger.fault":
            ch = self._charger(a.subject)
            if ch is None:
                return
            ch.fault_id = a.id
            if ch.session_id:
                self._abort_session(ch, reason="charger_fault")
            ch.state = "fault"
            ch.p = 0.0
            self._emit("charger.state_changed", ch.id,
                       {"state": "fault", "reason": a.kind})
        elif a.kind == "bess.over_temp":
            self.bess.state = "derated"
            # 手动注入时让温度传感器立即读到过温，而不是等热模型慢慢爬升
            self.bess.t_cell = max(self.bess.t_cell, 42.0)
            self._emit("bess.state_changed", "BESS-01",
                       {"state": "derated", "reason": a.kind})
        # pv.cloud_drop / grid.overload 只改系数，等 _update_anomalies 统一刷新

    def _restore_anomaly(self, a: Anomaly) -> None:
        if a.kind == "charger.fault":
            ch = self._charger(a.subject)
            if ch is not None and ch.fault_id == a.id:
                ch.fault_id = None
                ch.state = "idle"
                ch.p = 0.0
                self._emit("charger.state_changed", ch.id,
                           {"state": "idle", "reason": "anomaly_cleared"})
        elif a.kind == "bess.over_temp":
            self._emit("bess.state_changed", "BESS-01",
                       {"state": "standby", "reason": "anomaly_cleared"})

    # ------------------------------------------------------------------
    # 到达
    # ------------------------------------------------------------------
    def _arrivals(self, dt: float) -> None:
        busy = sum(1 for c in self.chargers if c.state in ("arriving", "charging", "done"))
        idle = sum(1 for c in self.chargers if c.state == "idle")
        n = self.arrivals.draw(
            self.t_virtual, dt,
            queue_len=len(self.queue), busy=busy, idle=idle,
        )
        for _ in range(n):
            v = self._make_vehicle()
            self._count("arrivals")
            if len(self.queue) >= self.queue_cap:
                self._count("rejected")
                self._emit("session.rejected", "ST-01", {
                    "reason": "queue_full",
                    "plate": v.plate,
                    "model": v.model_name,
                    "queue_len": len(self.queue),
                    "queue_capacity": self.queue_cap,
                })
            else:
                self.queue.append(v)
                self._count("accepted")
                self._emit("session.requested", "ST-01", {
                    "vehicle_id": v.id,
                    "plate": v.plate,
                    "model": v.model_name,
                    "model_code": v.model_code,
                    "capacity_kwh": v.capacity_kwh,
                    "soc_start": v.soc_start,
                    "soc_target": v.soc_target,
                    "queue_len": len(self.queue),
                    "priority": v.priority,
                    "inserted": v.priority,
                })

    def _make_vehicle(self) -> Vehicle:
        weights = [m["weight"] for m in VEHICLES]
        idx = int(self.rngs.vehicle.choice(len(VEHICLES), p=weights))
        model = VEHICLES[idx]
        used = {v.plate for v in self.queue} | {
            s.vehicle.plate for s in self.sessions.values()
        }
        plate = ""
        for _ in range(24):
            plate = "豫H·" + "".join(
                str(int(d)) for d in self.rngs.vehicle.integers(0, 10, 5)
            )
            if plate not in used:
                break
        self._vehicle_seq += 1
        soc0 = float(self.rngs.vehicle.normal(0.22, 0.10))
        return Vehicle(
            id=f"V{self._vehicle_seq:06d}",
            plate=plate,
            model_code=str(model["code"]),
            model_name=str(model["name"]),
            color=str(model["color"]),
            capacity_kwh=float(model["capacity_kwh"]),
            max_kw=float(model["max_charge_kw"]),
            soc_start=round(max(0.06, min(0.55, soc0)), 3),
            soc_target=round(float(self.rngs.vehicle.uniform(0.80, 0.95)), 3),
            t_request=self.t_virtual,
        )

    # ------------------------------------------------------------------
    # 派桩
    # ------------------------------------------------------------------
    def _assign_queue(self) -> None:
        if self.t_virtual < self._next_assign_at or not self.queue:
            return
        free = [
            c for c in sorted(self.chargers, key=lambda x: x.id)
            if c.state == "idle" and c.fault_id is None
            and (c.blocked_until is None or self.t_virtual >= c.blocked_until)
        ]
        if not free:
            return

        v = self.queue.pop(0)
        ch = free[0]
        self._session_seq += 1
        sid = f"S{self.t_virtual:%Y%m%d%H%M%S}{self._session_seq:03d}"
        s = Session(
            id=sid,
            vehicle=v,
            charger_id=ch.id,
            t_start=self.t_virtual,
            t_plug=self.t_virtual + timedelta(seconds=PLUG_DELAY_S),
            soc=v.soc_start,
        )
        self.sessions[sid] = s
        ch.session_id = sid
        ch.state = "arriving"
        ch.p = 0.0
        self._next_assign_at = self.t_virtual + timedelta(seconds=ASSIGN_INTERVAL_S)
        self._emit("session.started", ch.id, {
            "session_id": sid,
            "plate": v.plate,
            "model": v.model_name,
            "soc_start": v.soc_start,
            "soc_target": v.soc_target,
            "wait_s": int((self.t_virtual - v.t_request).total_seconds()),
            "plug_in_s": PLUG_DELAY_S,
            "priority": v.priority,
            "inserted": v.priority,
        })

    # ------------------------------------------------------------------
    # 充电
    # ------------------------------------------------------------------
    def _deliver(self, dt: float) -> None:
        raw: dict[str, float] = {}
        for ch in self.chargers:
            if ch.state == "fault":
                ch.p = 0.0
                continue
            s = self.sessions.get(ch.session_id) if ch.session_id else None
            if s is None:
                ch.p = 0.0
                if ch.state != "idle":
                    ch.state = "idle"
                continue
            if s.status == "arriving":
                ch.p = 0.0
                if self.t_virtual >= s.t_plug:
                    s.status = "charging"
                    ch.state = "charging"
                    if s.eta_s is None:
                        need_kwh = max(
                            0.0,
                            (s.vehicle.soc_target - s.soc) * s.vehicle.capacity_kwh,
                        )
                        power = max(
                            1.0,
                            min(s.vehicle.max_kw, ch.limit_kw or ch.rated_kw),
                        )
                        s.eta_s = need_kwh / power * 3600.0
                    self._emit("session.plugged", ch.id, {
                        "session_id": s.id,
                        "plate": s.vehicle.plate,
                        "soc_start": round(s.soc, 3),
                        "eta_s": int(s.eta_s or 0),
                    })
                continue
            if s.status != "charging":
                ch.p = 0.0
                continue
            limit = ch.limit_kw if ch.limit_kw is not None else ch.rated_kw
            raw[s.id] = min(ch.rated_kw, s.vehicle.max_kw, limit) * charge_curve(s.soc)

        p_ev_raw = sum(raw.values())
        headroom = TRANSFORMER_KW - (p_ev_raw + STATION["aux_kw"] - self.pv_p)
        derate = 1.0
        if headroom < 0 and p_ev_raw > 0:
            derate = max(0.15, 1.0 + headroom / p_ev_raw)
            self._emit("station.derated", "ST-01", {
                "factor": round(derate, 3),
                "reason": "transformer_headroom",
            })
        self._derate = derate
        factor = derate * self._ev_factor
        price = tariff_at(self.t_virtual.hour)[1]

        for ch in self.chargers:
            s = self.sessions.get(ch.session_id) if ch.session_id else None
            if s is None or s.status != "charging":
                continue
            p = raw.get(s.id, 0.0) * factor
            ch.p = round(p, 3)
            if p <= 0:
                continue
            e = p * dt / 3600.0
            s.energy_kwh += e
            s.cost_yuan += e * price
            s.p_kw = p
            s.soc = min(1.0, s.soc + e / s.vehicle.capacity_kwh)
            ch.total_kwh += e
            self._count("ev_energy_today", e)
            if s.soc >= s.vehicle.soc_target - 1e-9:
                self._finish_charge(ch, s)

        for sid, s in list(self.sessions.items()):
            if s.status == "done" and s.t_done is not None:
                if (self.t_virtual - s.t_done).total_seconds() >= KERNEL["done_hold_s"]:
                    self._end_session(sid)

    def _finish_charge(self, ch: Charger, s: Session) -> None:
        s.status = "done"
        s.t_done = self.t_virtual
        s.soc = min(1.0, s.soc)
        ch.state = "done"
        ch.p = 0.0
        self._count("completed")
        charge_s = int((self.t_virtual - s.t_plug).total_seconds())
        eta_s = int(s.eta_s or 0)
        self._emit("session.completed", ch.id, {
            "session_id": s.id,
            "plate": s.vehicle.plate,
            "energy_kwh": round(s.energy_kwh, 2),
            "cost_yuan": round(s.cost_yuan, 2),
            "soc_end": round(s.soc, 3),
            "duration_s": int((self.t_virtual - s.t_start).total_seconds()),
            "charge_duration_s": max(0, charge_s),
            "eta_s": eta_s,
            "delay_s": max(0, charge_s - eta_s),
        })

    def _end_session(self, sid: str) -> None:
        s = self.sessions.pop(sid, None)
        if s is None:
            return
        ch = self._charger(s.charger_id)
        if ch is not None:
            ch.state = "idle"
            ch.session_id = None
            ch.p = 0.0
            ch.blocked_until = self.t_virtual + timedelta(seconds=CLEARING_S)
        self._emit("session.ended", s.charger_id, {
            "session_id": s.id,
            "plate": s.vehicle.plate,
            "energy_kwh": round(s.energy_kwh, 2),
            "cost_yuan": round(s.cost_yuan, 2),
            "soc_end": round(s.soc, 3),
            "duration_s": int((self.t_virtual - s.t_start).total_seconds()),
        })

    def _abort_session(self, ch: Charger, reason: str) -> None:
        sid = ch.session_id
        s = self.sessions.get(sid) if sid else None

        # 已经充满、只是还占着车位的会话不算"中止"：走正常离场，避免
        # completed 与 aborted 同时出现、把终态统计算成负数。
        if s is not None and s.status == "done":
            self._end_session(s.id)
            ch.session_id = None
            ch.p = 0.0
            return

        if sid:
            self.sessions.pop(sid, None)
        if s is not None:
            s.status = "aborted"
            s.t_done = self.t_virtual
            self._count("aborted")
            self._emit("session.aborted", ch.id, {
                "session_id": s.id,
                "plate": s.vehicle.plate,
                "reason": reason,
                "soc_end": round(s.soc, 3),
                "energy_kwh": round(s.energy_kwh, 2),
                "duration_s": int((self.t_virtual - s.t_start).total_seconds()),
            })
        ch.session_id = None
        ch.p = 0.0

    # ------------------------------------------------------------------
    # 储能与功率平衡
    # ------------------------------------------------------------------
    def _dispatch_bess(self, dt: float) -> None:
        b = self.bess
        cap = STATION["bess_capacity_kwh"]
        eta = STATION["bess_eta"]
        p_max = STATION["bess_power_kw"] * self._bess_factor
        p_ev = sum(c.p for c in self.chargers)
        net = p_ev + STATION["aux_kw"] - self.pv_p
        period, _ = tariff_at(self.t_virtual.hour)

        room_ch = max(0.0, (STATION["bess_soc_max"] - b.soc) * cap / eta)
        room_dis = max(0.0, (b.soc - STATION["bess_soc_min"]) * cap * eta)
        kw_ch = min(p_max, room_ch * 3600.0 / max(dt, 1e-6))
        kw_dis = min(p_max, room_dis * 3600.0 / max(dt, 1e-6))

        target = 0.0
        override_active = (b.override_until is not None
                           and self.t_virtual < b.override_until)
        if override_active:
            # 命令覆盖：短期按下发目标走，仍然受 SOC 边界与功率上限约束
            target = float(b.override_kw or 0.0)
        else:
            if b.override_until is not None:
                old = b.override_kw
                b.override_kw = None
                b.override_until = None
                b.override_by = None
                b.override_reason = ""
                self._emit("bess.override_cleared", "BESS-01",
                           {"kw": old, "reason": "expired"})
            if period == "valley" and b.soc < 0.80:
                target = -min(kw_ch, max(0.0, TRANSFORMER_KW - net))
            elif period == "peak" and net > 0 and b.soc > 0.15:
                target = min(kw_dis, net)
            elif net < -5 and b.soc < 0.90:
                target = -min(kw_ch, -net)

        target = max(-kw_ch, min(kw_dis, target))
        step_kw = 80.0 * dt
        if abs(target - b.p) <= 1.0:
            b.p = target
        else:
            b.p += max(-step_kw, min(step_kw, target - b.p))
        if abs(b.p) < 1.0:
            b.p = 0.0

        e = b.p * dt / 3600.0
        if b.p < 0:
            b.soc += (-e) * eta / cap
        else:
            b.soc -= e / (cap * eta)
        b.soc = max(STATION["bess_soc_min"], min(STATION["bess_soc_max"], b.soc))
        b.throughput_kwh += abs(e)
        b.cycles = b.throughput_kwh / (2 * cap)

        if self._bess_factor < 0.999:
            new_state = "derated"
        elif b.p < -1:
            new_state = "charging"
        elif b.p > 1:
            new_state = "discharging"
        else:
            new_state = "standby"
        if new_state != b.state:
            b.state = new_state
            self._emit("bess.state_changed", "BESS-01",
                       {"state": new_state, "soc": round(b.soc, 4)})

        over_temp = self._bess_factor < 0.999
        t_target = 24.0 + abs(b.p) / max(p_max, 1e-6) * 14.0 + (12.0 if over_temp else 0.0)
        b.t_cell += (t_target - b.t_cell) * min(1.0, dt / 900.0)

    def _balance(self, dt: float) -> None:
        p_ev = sum(c.p for c in self.chargers)
        self.p_grid = p_ev + STATION["aux_kw"] - self.pv_p - self.bess.p
        self.load_rate = self.p_grid / TRANSFORMER_KW

        price = tariff_at(self.t_virtual.hour)[1]
        e_grid = self.p_grid * dt / 3600.0
        if e_grid >= 0:
            self._count("cost_today", e_grid * price)
            self._count("import_energy_today", e_grid)
        else:
            self._count("cost_today", e_grid * EXPORT_PRICE)
            self._count("export_energy_today", -e_grid)
        self._count("pv_energy_today", self.pv_p * dt / 3600.0)
        self._peak(self.p_grid)

    # ------------------------------------------------------------------
    # 快照
    # ------------------------------------------------------------------
    def _maybe_snapshot(self) -> None:
        if (self.t_virtual - self.last_snapshot_at).total_seconds() < KERNEL["snapshot_s"]:
            return
        self.last_snapshot_at = self.t_virtual
        self._emit("state.snapshot", "ST-01", {
            "t_virtual": _iso(self.t_virtual),
            "pv": round(self.pv_p, 1),
            "ev": round(sum(c.p for c in self.chargers), 1),
            "bess": round(self.bess.p, 1),
            "soc": round(self.bess.soc, 4),
            "grid": round(self.p_grid, 1),
            "load_rate": round(self.load_rate, 4),
            "price": tariff_at(self.t_virtual.hour)[1],
            "queue": len(self.queue),
            "active": sum(1 for c in self.chargers if c.state == "charging"),
            "anomalies": len(self.anomalies.active),
        })

    def snapshot(self) -> dict:
        c = self.counters
        chargers = []
        for ch in sorted(self.chargers, key=lambda x: x.id):
            s = self.sessions.get(ch.session_id) if ch.session_id else None
            chargers.append({
                "id": ch.id,
                "name": ch.name,
                "state": ch.state,
                "p": round(ch.p, 1),
                "rated_kw": ch.rated_kw,
                "limit_kw": ch.limit_kw,
                "session": None if s is None else {
                    "id": s.id,
                    "plate": s.vehicle.plate,
                    "model": s.vehicle.model_name,
                    "model_code": s.vehicle.model_code,
                    "color": s.vehicle.color,
                    "status": s.status,
                    "capacity_kwh": s.vehicle.capacity_kwh,
                    "soc": round(s.soc, 4),
                    "soc_target": s.vehicle.soc_target,
                    "energy_kwh": round(s.energy_kwh, 2),
                    "cost_yuan": round(s.cost_yuan, 2),
                    "progress": round(s.progress, 4),
                },
            })

        period, price = tariff_at(self.t_virtual.hour)
        active_anomalies = [a.to_dict() for a in self.anomalies.active]
        detector = getattr(self, "detector", None)
        detections = detector.to_list() if detector is not None else []
        if detector is not None:
            alarms = [
                {"id": d["id"], "t_virtual": d["t_detected"],
                 "level": d["severity"], "code": d["kind"],
                 "message": d["detail"], "cleared": 0,
                 "confidence": d["confidence"], "source": "detected"}
                for d in detections
            ]
        else:
            alarms = [
                {"id": a.id, "t_virtual": _iso(a.raised_at), "level": a.severity,
                 "code": a.kind, "message": a.detail, "cleared": 0,
                 "source": "injected"}
                for a in self.anomalies.active
            ]
        elapsed_days = max(
            0.0, (self.t_virtual - self.horizon_start).total_seconds() / 86400.0
        )
        remaining_s = max(
            0, int((self.horizon_end - self.t_virtual).total_seconds())
        )
        return {
            "t_virtual": _iso(self.t_virtual),
            "mode": self.mode,
            "clock": {
                "speed": self.speed,
                "paused": self.paused,
                "ended": self.ended,
                "tick_s": KERNEL["tick_s"],
                "last_dt": round(self.last_dt, 3),
            },
            "horizon": {
                "days": self.horizon_days,
                "start": _iso(self.horizon_start),
                "end": _iso(self.horizon_end),
                "elapsed_days": round(elapsed_days, 3),
                "remaining_s": remaining_s,
                "ended": self.ended,
            },
            "tariff": {"period": period, "price": price,
                       "label": {"valley": "谷", "flat": "平", "peak": "峰"}[period]},
            "pv": {"p": round(self.pv_p, 1), "irradiance": round(self.pv_irr, 1),
                   "t_module": round(self.pv_tmod, 1), "kwp": STATION["pv_kwp"],
                   "factor": self._pv_factor},
            "bess": {"soc": round(self.bess.soc, 4), "p": round(self.bess.p, 1),
                     "state": self.bess.state, "t_cell": round(self.bess.t_cell, 1),
                     "cycles": round(self.bess.cycles, 3),
                     "factor": self._bess_factor,
                     "override": None if self.bess.override_kw is None else {
                         "kw": self.bess.override_kw,
                         "until": _iso(self.bess.override_until) if self.bess.override_until else None,
                         "by": self.bess.override_by,
                         "reason": self.bess.override_reason,
                     }},
            "ev": {
                "p": round(sum(ch.p for ch in self.chargers), 1),
                "active": sum(1 for ch in self.chargers if ch.state == "charging"),
                "queue": len(self.queue),
                "accepted_today": c.accepted,
                "rejected_today": c.rejected,
                "queue_list": [
                    {"plate": v.plate, "model_code": v.model_code,
                     "model": v.model_name, "color": v.color,
                     "arrived_at": _iso(v.t_request),
                     "priority": v.priority,
                     "waited_s": int((self.t_virtual - v.t_request).total_seconds())}
                    for v in self.queue[:8]
                ],
            },
            "station": {
                "p_grid": round(self.p_grid, 1),
                "p_aux": STATION["aux_kw"],
                "load_rate": round(self.load_rate, 4),
                "grid_alarm": self._grid_alarm,
                "transformer_kw": round(TRANSFORMER_KW, 1),
                "cost_today": round(c.cost_today, 2),
                "pv_energy_today": round(c.pv_energy_today, 1),
                "ev_energy_today": round(c.ev_energy_today, 1),
                "import_energy_today": round(c.import_energy_today, 1),
                "export_energy_today": round(c.export_energy_today, 1),
                "peak_demand": round(c.peak_demand, 1),
                "derate": round(self._derate, 3),
                "anomalies": len(active_anomalies),
            },
            "counters": {
                "arrivals_today": c.arrivals,
                "accepted_today": c.accepted,
                "rejected_today": c.rejected,
                "completed_today": c.completed,
                "aborted_today": c.aborted,
                "last_seq": self.store.last_seq(),
            },
            "totals": {
                "arrivals": self.totals.arrivals,
                "accepted": self.totals.accepted,
                "rejected": self.totals.rejected,
                "completed": self.totals.completed,
                "aborted": self.totals.aborted,
                "cost": round(self.totals.cost_today, 2),
                "pv_energy": round(self.totals.pv_energy_today, 1),
                "ev_energy": round(self.totals.ev_energy_today, 1),
                "peak_demand": round(self.totals.peak_demand, 1),
            },
            "chargers": chargers,
            "anomalies": active_anomalies,
            "alarms": alarms,
            "detections": detections,
            "injected_anomalies": active_anomalies,
            "detector": {
                "active": len(detections),
                "interval_s": getattr(detector, "interval", None),
            },
        }

    # ------------------------------------------------------------------
    # 命令落点（只改状态，事件由 CommandExecutor 统一写）
    # ------------------------------------------------------------------
    def apply_bess_override(self, kw: float, duration_s: int,
                            by: str, reason: str) -> dict:
        self.bess.override_kw = float(kw)
        self.bess.override_until = self.t_virtual + timedelta(seconds=int(duration_s))
        self.bess.override_by = by
        self.bess.override_reason = reason
        return self.snapshot()["bess"]

    def restore_bess_override(self, *, kw: float | None,
                              until: str | datetime | None,
                              by: str | None, reason: str = "") -> dict:
        """按旧快照原样恢复覆盖状态，供执行失败后的补偿使用.

        与 apply_bess_override 的“从现在起持续 duration_s 秒”不同，这里恢复
        原始的绝对到期时间和归属元数据，不能把旧覆盖的剩余有效期重置。
        """
        if kw is None:
            self.bess.override_kw = None
            self.bess.override_until = None
            self.bess.override_by = None
            self.bess.override_reason = ""
        else:
            self.bess.override_kw = float(kw)
            if until is None:
                self.bess.override_until = None
            elif isinstance(until, datetime):
                self.bess.override_until = until
            else:
                self.bess.override_until = datetime.fromisoformat(until)
            self.bess.override_by = by
            self.bess.override_reason = reason or ""
        return self.snapshot()["bess"]

    def clear_bess_override(self, by: str, reason: str) -> dict:
        self.bess.override_kw = None
        self.bess.override_until = None
        self.bess.override_by = None
        self.bess.override_reason = ""
        return self.snapshot()["bess"]

    def apply_charger_limit(self, charger_id: str, kw: float) -> dict | None:
        ch = self._charger(charger_id)
        if ch is None:
            return None
        ch.limit_kw = float(kw)
        return {"id": ch.id, "limit_kw": ch.limit_kw, "rated_kw": ch.rated_kw}

    def clear_charger_limit(self, charger_id: str) -> dict | None:
        ch = self._charger(charger_id)
        if ch is None:
            return None
        ch.limit_kw = None
        return {"id": ch.id, "limit_kw": None, "rated_kw": ch.rated_kw}

    # ------------------------------------------------------------------
    # 工具
    # ------------------------------------------------------------------
    def _count(self, name: str, value: float = 1) -> None:
        setattr(self.counters, name, getattr(self.counters, name) + value)
        setattr(self.totals, name, getattr(self.totals, name) + value)

    def _peak(self, value: float) -> None:
        self.counters.peak_demand = max(self.counters.peak_demand, value)
        self.totals.peak_demand = max(self.totals.peak_demand, value)

    def _charger(self, charger_id: str) -> Charger | None:
        for ch in self.chargers:
            if ch.id == charger_id:
                return ch
        return None

    def _roll_day(self) -> None:
        self.day_key = self.t_virtual.date()
        self.counters.reset()
