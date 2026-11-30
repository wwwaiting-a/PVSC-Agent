"""内置工具：读取、指标、储能/桩控制、维修通知、电话。

工具是 Agent 唯一的动作入口：
* 读工具自动执行；
* 写工具走 CommandExecutor（校验/回读/补偿）；
* 外部工具走 NotificationProvider（可模拟、可 webhook）。
"""

from __future__ import annotations

import os
from datetime import datetime

from ..commands.schemas import Command
from ..config import AGENT, STATION
from ..models.lp_plan import build_day_ahead
from .providers import NotificationProvider
from .registry import ToolContext, ToolRegistry
from .spec import ToolSpec

METRIC_MAP = {
    "p_pv": "pv",
    "p_ev": "ev",
    "p_bess": "bess",
    "p_grid": "grid",
    "soc": "soc",
    "load_rate": "load_rate",
    "price": "price",
}


class TwinTools:
    def __init__(self, sim, store, commands, provider: NotificationProvider) -> None:
        self.sim = sim
        self.store = store
        self.commands = commands
        self.provider = provider

    # ------------------------------------------------------------------
    # 注册
    # ------------------------------------------------------------------
    def register(self, reg: ToolRegistry) -> None:
        reg.register(ToolSpec(
            name="read_state",
            description="读取当前站级/设备级运行快照：光伏、储能 SOC/功率、充电负荷、排队、关口、当前异常。",
            parameters={"type": "object", "properties": {}, "required": []},
            permission="read",
            handler=self.read_state,
        ))
        reg.register(ToolSpec(
            name="read_series",
            description="读取最近一段时间的时序采样（来自 state.snapshot 事件），用于判断趋势。",
            parameters={
                "type": "object",
                "properties": {
                    "metrics": {
                        "type": "array",
                        "items": {"type": "string",
                                  "enum": list(METRIC_MAP)},
                        "description": "指标名，默认 p_pv,p_ev,p_bess,p_grid",
                    },
                    "limit": {"type": "integer", "minimum": 5, "maximum": 240,
                              "description": "最多返回多少个采样点"},
                },
                "required": [],
            },
            permission="read",
            handler=self.read_series,
        ))
        reg.register(ToolSpec(
            name="list_events",
            description="读取最近事件流；可按类型前缀过滤，例如 anomaly、command、session。",
            parameters={
                "type": "object",
                "properties": {
                    "since": {"type": "integer", "minimum": 0,
                              "description": "从该 seq 之后开始；0 表示最近 N 条"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                    "type_prefix": {"type": "string",
                                    "description": "事件类型前缀，如 anomaly."},
                },
                "required": [],
            },
            permission="read",
            handler=self.list_events,
        ))
        reg.register(ToolSpec(
            name="get_metrics",
            description="从事件日志重算运行指标：会话完成率、平均等待、排队峰值、异常数、电量与电费。",
            parameters={"type": "object", "properties": {}, "required": []},
            permission="read",
            handler=self.get_metrics,
        ))
        reg.register(ToolSpec(
            name="read_anomalies",
            description="读取当前 active 异常和最近的异常事件（raised/cleared）。",
            parameters={"type": "object", "properties": {}, "required": []},
            permission="read",
            handler=self.read_anomalies,
        ))
        reg.register(ToolSpec(
            name="solve_plan",
            description="求解日前 96 段 LP（Q1 站点版），返回费用/峰值/逐小时计划，用于和当前运行对比。",
            parameters={
                "type": "object",
                "properties": {
                    "day": {"type": "string",
                            "description": "计划日，YYYY-MM-DD；默认当前虚拟日期"},
                    "soc_start_kwh": {"type": "number",
                                      "description": "日初储电量 kWh；默认用当前 SOC 折算"},
                },
                "required": [],
            },
            permission="read",
            handler=self.solve_plan,
        ))
        reg.register(ToolSpec(
            name="set_bess_power",
            description="下发储能短期功率目标（正=放电，负=充电），带持续时间和说明；需要授权。",
            parameters={
                "type": "object",
                "properties": {
                    "kw": {"type": "number", "minimum": -200, "maximum": 200,
                           "description": "目标功率，正放电、负充电"},
                    "duration_s": {"type": "integer", "minimum": 60, "maximum": 3600,
                                   "description": "覆盖持续时间（秒）"},
                    "reason": {"type": "string", "description": "下发原因，会写入事件"},
                    "idempotency_key": {"type": "string"},
                },
                "required": ["kw", "reason"],
            },
            permission="write",
            handler=self.set_bess_power,
        ))
        reg.register(ToolSpec(
            name="set_charger_limit",
            description="限制某台充电桩的功率上限（0–120 kW）；需要授权。",
            parameters={
                "type": "object",
                "properties": {
                    "charger_id": {"type": "string",
                                   "description": "例如 DC-03"},
                    "kw": {"type": "number", "minimum": 0, "maximum": 120},
                    "reason": {"type": "string"},
                    "idempotency_key": {"type": "string"},
                },
                "required": ["charger_id", "kw", "reason"],
            },
            permission="write",
            handler=self.set_charger_limit,
        ))
        reg.register(ToolSpec(
            name="clear_bess_override",
            description="清除储能短期功率覆盖，回到自动调度；需要授权。",
            parameters={
                "type": "object",
                "properties": {"reason": {"type": "string"}},
                "required": ["reason"],
            },
            permission="write",
            handler=self.clear_bess_override,
        ))
        reg.register(ToolSpec(
            name="notify_maintenance",
            description="向运维系统发送告警：优先钉钉群机器人，其次通用 webhook；未配置时生成模拟工单号。",
            parameters={
                "type": "object",
                "properties": {
                    "severity": {"type": "string",
                                 "enum": ["info", "warning", "critical"]},
                    "title": {"type": "string"},
                    "detail": {"type": "string"},
                    "device": {"type": "string"},
                    "anomaly_id": {"type": "string"},
                },
                "required": ["severity", "title", "detail"],
            },
            permission="external",
            handler=self.notify_maintenance,
        ))
        reg.register(ToolSpec(
            name="place_call",
            description="给值班人员拨打电话：优先 Twilio 语音（TTS），其次通用 webhook；未配置时模拟通话。",
            parameters={
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "电话号码；空则用 OPS_PHONE"},
                    "message": {"type": "string"},
                    "urgency": {"type": "string", "enum": ["low", "normal", "high"]},
                    "device": {"type": "string"},
                    "anomaly_id": {"type": "string"},
                },
                "required": ["message"],
            },
            permission="external",
            handler=self.place_call,
        ))

    # ------------------------------------------------------------------
    # 读
    # ------------------------------------------------------------------
    def read_state(self, ctx: ToolContext) -> dict:
        s = self.sim.snapshot()
        return {
            "t_virtual": s["t_virtual"],
            "tariff": s["tariff"],
            "clock": s["clock"],
            "pv": {"p": s["pv"]["p"], "irradiance": s["pv"]["irradiance"],
                   "factor": s["pv"]["factor"]},
            "bess": {
                "soc": s["bess"]["soc"], "p": s["bess"]["p"],
                "state": s["bess"]["state"], "t_cell": s["bess"]["t_cell"],
                "factor": s["bess"]["factor"], "override": s["bess"]["override"],
            },
            "ev": {
                "p": s["ev"]["p"], "active": s["ev"]["active"],
                "queue": s["ev"]["queue"],
                "accepted_today": s["ev"]["accepted_today"],
                "rejected_today": s["ev"]["rejected_today"],
            },
            "station": {
                "p_grid": s["station"]["p_grid"],
                "load_rate": s["station"]["load_rate"],
                "peak_demand": s["station"]["peak_demand"],
                "cost_today": s["station"]["cost_today"],
                "anomalies": s["station"]["anomalies"],
            },
            "chargers": [
                {"id": c["id"], "state": c["state"], "p": c["p"],
                 "limit_kw": c["limit_kw"],
                 "soc": (c["session"] or {}).get("soc"),
                 "soc_target": (c["session"] or {}).get("soc_target")}
                for c in s["chargers"]
            ],
            "anomalies": s["anomalies"],
            "totals": s["totals"],
        }

    def read_series(self, ctx: ToolContext, metrics: list[str] | None = None,
                    limit: int = 30) -> dict:
        metrics = metrics or ["p_pv", "p_ev", "p_bess", "p_grid"]
        keys = [m for m in metrics if m in METRIC_MAP]
        if not keys:
            return {"metrics": [], "points": 0, "series": {}}
        rows = self.store.by_type("state.snapshot", max(5, min(240, int(limit))))
        series = {m: [] for m in keys}
        for ev in rows:
            for m in keys:
                k = METRIC_MAP[m]
                if k in ev.payload:
                    series[m].append([ev.t_virtual, ev.payload[k]])
        return {"metrics": keys, "points": len(rows), "series": series}

    def list_events(self, ctx: ToolContext, since: int = 0, limit: int = 20,
                    type_prefix: str | None = None) -> dict:
        limit = max(1, min(100, int(limit)))
        events = self.store.since(int(since), limit) if since > 0 else self.store.recent(limit)
        if type_prefix:
            events = [e for e in events if e.type.startswith(type_prefix)]
        return {
            "count": len(events),
            "events": [
                {"seq": e.seq, "t_virtual": e.t_virtual, "type": e.type,
                 "subject": e.subject, "payload": e.payload}
                for e in events
            ],
        }

    def get_metrics(self, ctx: ToolContext) -> dict:
        events = self.store.since(0, 100000)
        started = [e for e in events if e.type == "session.started"]
        completed = [e for e in events if e.type == "session.completed"]
        aborted = [e for e in events if e.type == "session.aborted"]
        snaps = [e for e in events if e.type == "state.snapshot"]
        raised = [e for e in events if e.type == "anomaly.raised"]
        waits = [e.payload.get("wait_s", 0) for e in started]
        max_queue = max((int(e.payload.get("queue", 0)) for e in snaps), default=0)
        s = self.sim.snapshot()
        return {
            "sessions_started": len(started),
            "sessions_completed": len(completed),
            "sessions_aborted": len(aborted),
            "sessions_active": len(self.sim.sessions),
            "completion_rate": round(len(completed) / len(started), 4) if started else 0.0,
            "avg_wait_s": round(sum(waits) / len(waits), 1) if waits else 0.0,
            "max_queue": max_queue,
            "anomalies_active": len(self.sim.anomalies.active),
            "anomalies_raised": len(raised),
            "ev_energy_kwh": s["totals"]["ev_energy"],
            "pv_energy_kwh": s["totals"]["pv_energy"],
            "cost_yuan": s["totals"]["cost"],
            "peak_demand_kw": s["totals"]["peak_demand"],
            "bess_soc": s["bess"]["soc"],
            "queue_now": s["ev"]["queue"],
            "utilization_now": round(s["ev"]["active"] / max(1, len(s["chargers"])), 4),
        }

    def read_anomalies(self, ctx: ToolContext) -> dict:
        active = [a.to_dict() for a in self.sim.anomalies.active]
        recent = [
            {"seq": e.seq, "t_virtual": e.t_virtual, "type": e.type,
             "subject": e.subject, "payload": e.payload}
            for e in self.store.by_type("anomaly.raised", 10)
        ]
        return {"active": active, "recent_raised": recent}

    def solve_plan(self, ctx: ToolContext, day: str | None = None,
                   soc_start_kwh: float | None = None) -> dict:
        """Q1 日前 LP；默认用当前 SOC 与当前日期。"""
        if day:
            try:
                d = datetime.fromisoformat(day)
            except ValueError as exc:
                raise ValueError(f"day 格式错误: {day}") from exc
            d = d.replace(tzinfo=self.sim.t_virtual.tzinfo)
        else:
            d = self.sim.t_virtual.replace(hour=0, minute=0, second=0, microsecond=0)
        soc = (float(soc_start_kwh) if soc_start_kwh is not None
               else self.sim.bess.soc * STATION["bess_capacity_kwh"])
        plan = build_day_ahead(d, soc_start_kwh=soc)
        steps = plan["steps"]
        hourly = [steps[i] for i in range(0, len(steps), 4)]
        return {
            "mode": "q1_day_ahead",
            "day": plan["day"],
            "summary": plan["summary"],
            "solver": plan["solver"],
            "soc_start_kwh": round(soc, 1),
            "hourly": hourly,
        }

    # ------------------------------------------------------------------
    # 写
    # ------------------------------------------------------------------
    def set_bess_power(self, ctx: ToolContext, kw: float,
                       duration_s: int = 600, reason: str = "",
                       idempotency_key: str | None = None) -> dict:
        cmd = Command(
            action="set_bess_power", target="BESS-01",
            params={"kw": float(kw), "duration_s": int(duration_s)},
            actor=ctx.actor, approved_by=ctx.approved_by,
            reason=reason, idempotency_key=idempotency_key,
        )
        return self.commands.execute(cmd).model_dump()

    def set_charger_limit(self, ctx: ToolContext, charger_id: str, kw: float,
                          reason: str = "",
                          idempotency_key: str | None = None) -> dict:
        cmd = Command(
            action="set_charger_limit", target=charger_id,
            params={"kw": float(kw)},
            actor=ctx.actor, approved_by=ctx.approved_by,
            reason=reason, idempotency_key=idempotency_key,
        )
        return self.commands.execute(cmd).model_dump()

    def clear_bess_override(self, ctx: ToolContext, reason: str = "",
                            idempotency_key: str | None = None) -> dict:
        cmd = Command(
            action="clear_bess_override", target="BESS-01",
            params={}, actor=ctx.actor, approved_by=ctx.approved_by,
            reason=reason, idempotency_key=idempotency_key,
        )
        return self.commands.execute(cmd).model_dump()

    # ------------------------------------------------------------------
    # 外部
    # ------------------------------------------------------------------
    async def notify_maintenance(self, ctx: ToolContext, severity: str, title: str,
                                 detail: str, device: str = "",
                                 anomaly_id: str = "") -> dict:
        return await self.provider.notify_maintenance(
            severity=severity, title=title, detail=detail,
            device=device, anomaly_id=anomaly_id,
        )

    async def place_call(self, ctx: ToolContext, message: str,
                         to: str | None = None, urgency: str = "high",
                         device: str = "", anomaly_id: str = "") -> dict:
        return await self.provider.place_call(
            to=to or os.getenv("OPS_PHONE", "").strip() or str(AGENT["ops_phone"]),
            message=message,
            urgency=urgency, device=device, anomaly_id=anomaly_id,
        )
